"""Read-only kungfu classification from independently verified local history."""
import asyncio
from collections import Counter
from copy import deepcopy
import math
import time
from typing import Any, Dict, Optional

from src.domain.kungfu_catalog import KUNGFU_BY_ID


_WINDOW_SECONDS = 14 * 24 * 60 * 60
_MAX_SAMPLES = 10
_MIN_VOTES = 3
_MAX_ID = (1 << 63) - 1


def _positive_id(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return int(value) if 0 < value <= _MAX_ID else None
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 19:
        number = int(value)
        return number if 0 < number <= _MAX_ID else None
    return None


def _timestamp(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _scope_equal(left: Any, right: Any) -> bool:
    return (isinstance(left, dict) and isinstance(right, dict) and left.keys() == right.keys()
            and all(type(left[key]) is type(value) and left[key] == value
                    for key, value in right.items()))


def _valid_scope(scope: Any) -> bool:
    return (isinstance(scope, dict)
            and set(scope) == {"season_id", "season_start", "pvp_type", "algorithm_version"}
            and isinstance(scope["season_id"], str) and bool(scope["season_id"].strip())
            and type(scope["season_start"]) is int and scope["season_start"] > 0
            and type(scope["pvp_type"]) is int and scope["pvp_type"] == 3
            and type(scope["algorithm_version"]) is int and scope["algorithm_version"] > 0)


class JjcRankingLocalKungfuService:
    """Use historical facts for this result only; never publish a profile cache."""

    def __init__(self, history_repo: Any, clock=time.time) -> None:
        self.history_repo, self.clock = history_repo, clock

    @staticmethod
    def _unknown(reason: str, fallback_reason: Optional[str]) -> Dict[str, Any]:
        return {"status": "unknown", "found": False, "kungfu": None, "kungfu_id": None,
                "reason": reason, "kungfu_unknown_reason": reason,
                "kungfu_fallback_reason": fallback_reason}

    async def resolve(
        self, member: Dict[str, Any], verified_identity: Dict[str, Any],
        scope: Dict[str, Any], anchor: float, fallback_reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Classify the repository's complete, twice-observed recent winning set.

        The proof is tied to this scope and anchor. Historical names and local
        role IDs deliberately do not participate after the digital identity
        has been independently verified. Invalid evidence fails the whole vote
        instead of being removed from its denominator.
        """
        if not _valid_scope(scope) or not _timestamp(anchor) or anchor < scope["season_start"]:
            return self._unknown("invalid_history_scope", fallback_reason)
        if not isinstance(verified_identity, dict) or not isinstance(member, dict):
            return self._unknown("identity_unverified", fallback_reason)
        proof = verified_identity.get("ranking_identity_evidence") if isinstance(verified_identity, dict) else None
        digital_id = _positive_id(verified_identity.get("global_id")) if isinstance(verified_identity, dict) else None
        if (verified_identity.get("status") != "verified" or digital_id is None
                or not isinstance(proof, dict) or _positive_id(proof.get("global_id")) != digital_id
                or not _scope_equal(proof.get("scope"), scope)
                or not _timestamp(proof.get("anchor")) or proof["anchor"] != anchor):
            return self._unknown("identity_unverified", fallback_reason)
        global_id = str(digital_id)
        # Explicit contradictions are never repaired by trusting the new proof.
        if member.get("global_id") not in (None, "") and _positive_id(member["global_id"]) != digital_id:
            return self._unknown("identity_conflict", fallback_reason)
        try:
            observation = await self.history_repo.read_recent_wins(global_id, scope, anchor)
        except asyncio.CancelledError:
            raise
        except (asyncio.TimeoutError, TimeoutError):
            return self._unknown("local_history_timeout", fallback_reason)
        except Exception:
            return self._unknown("local_history_read_failed", fallback_reason)
        if not isinstance(observation, dict) or observation.get("status") != "ok":
            reason = observation.get("reason") if isinstance(observation, dict) else None
            return self._unknown(reason if isinstance(reason, str) and reason else "invalid_history_response",
                                 fallback_reason)
        window_start = max(scope["season_start"], anchor - _WINDOW_SECONDS)
        observed_from, observed_to = observation.get("observed_from"), observation.get("observed_to")
        evaluated_at = self.clock()
        if (observation.get("window_start") != window_start or observation.get("window_end") != anchor
                or not _timestamp(observed_from) or not _timestamp(observed_to)
                or not _timestamp(evaluated_at) or not observed_from <= observed_to <= evaluated_at
                or not isinstance(observation.get("fingerprint"), str) or not observation["fingerprint"]
                or len(observation["fingerprint"]) > 256):
            return self._unknown("invalid_history_observation", fallback_reason)
        samples = observation.get("samples")
        if not isinstance(samples, list) or len(samples) > _MAX_SAMPLES:
            return self._unknown("evidence_conflict", fallback_reason)
        if not samples:
            return self._unknown("no_wins", fallback_reason)
        selected, seen = [], set()
        for sample in samples:
            if not isinstance(sample, dict):
                return self._unknown("evidence_conflict", fallback_reason)
            match_id, kungfu_id = _positive_id(sample.get("match_id")), _positive_id(sample.get("kungfu_id"))
            match_time, spelling = sample.get("match_time"), sample.get("kungfu")
            spec = KUNGFU_BY_ID.get(kungfu_id)
            if (match_id is None or match_id in seen or not _timestamp(match_time)
                    or not window_start <= match_time <= anchor or spec is None
                    or type(sample.get("roster_complete")) is not bool
                    or not isinstance(spelling, str) or spelling.strip() not in (spec.name, spec.pinyin)
                    or ("won" in sample and sample["won"] is not True)
                    or ("global_id" in sample and _positive_id(sample["global_id"]) != digital_id)
                    or ("season_id" in sample and sample["season_id"] != scope["season_id"])):
                return self._unknown("evidence_conflict", fallback_reason)
            seen.add(match_id)
            selected.append({"match_id": match_id, "match_time": match_time, "kungfu_id": kungfu_id,
                             "roster_complete": sample["roster_complete"]})
        if len(selected) < _MIN_VOTES:
            return self._unknown("insufficient_samples", fallback_reason)
        selected.sort(key=lambda item: (item["match_time"], item["match_id"]), reverse=True)
        counts = Counter(sample["kungfu_id"] for sample in selected)
        kungfu_id, votes = counts.most_common(1)[0]
        if votes < _MIN_VOTES or votes * 2 <= len(selected):
            return self._unknown("ambiguous_kungfu", fallback_reason)
        partial_ids = [sample["match_id"] for sample in selected if not sample["roster_complete"]]
        result = deepcopy(member)
        result.update({"status": "ok", "found": True, "global_id": global_id,
                       "kungfu": KUNGFU_BY_ID[kungfu_id].name, "kungfu_id": kungfu_id,
                       "kungfu_source": "local_match_history",
                       "kungfu_selected_source": "local_match_history",
                       "kungfu_freshness": "local_history", "kungfu_acquisition": "local",
                       "kungfu_verified_at": None, "kungfu_publish_version": None,
                       "kungfu_unknown_reason": None, "kungfu_fallback_reason": fallback_reason,
                       "ranking_identity_evidence": deepcopy(proof),
                       "kungfu_history_evidence": {
                           "algorithm": "recent_wins_v2", "algorithm_version": 2,
                           "scope": deepcopy(scope), "global_id": global_id,
                           "window_start": window_start, "window_end": anchor,
                           "match_ids": [sample["match_id"] for sample in selected],
                           "sample_count": len(selected), "winning_count": votes,
                           "partial_roster_count": len(partial_ids),
                           "partial_roster_match_ids": partial_ids,
                           "observed_at": selected[0]["match_time"], "evaluated_at": evaluated_at,
                           "observed_from": observed_from, "observed_to": observed_to,
                           "fingerprint": observation["fingerprint"],
                       }})
        return result
