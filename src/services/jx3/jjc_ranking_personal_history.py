"""Bounded read-only classification tied to one authoritative ranking SK01."""
import asyncio
from collections import Counter
from copy import deepcopy
import json
import time

from src.domain.kungfu_catalog import KUNGFU_BY_ID
from src.domain.jjc_personal_history import (SOURCE, PACKET_SOURCE, digest, positive, finite_time,
    valid_scope, source_member, validate_provenance, validate_personal_member)
from src.infra.tuilan_ranking_evidence_client import ranking_retry_after_seconds


_KUNGFUS = {spelling: item for item in KUNGFU_BY_ID.values() for spelling in (item.name, item.pinyin)}
_REASONS = frozenset(("invalid_personal_member", "invalid_personal_provenance", "personal_provenance_conflict",
    "invalid_personal_history_scope", "personal_identity_authority_forbidden", "personal_locator_conflict",
    "personal_history_paused", "personal_history_budget_exhausted", "personal_history_timeout",
    "personal_history_cancelled", "personal_history_auth_failure", "personal_history_rate_limited",
    "personal_history_upstream_failure", "personal_history_scan_incomplete", "personal_history_invalid_response",
    "personal_history_evidence_conflict", "personal_history_insufficient_samples",
    "personal_historical_server_unverified", "personal_weapon_invalid_response", "personal_history_changed",
    "personal_history_ambiguous_kungfu", "personal_history_unavailable"))


def unknown_packet(latest, reason):
    return {"source": PACKET_SOURCE, "match_id": latest["match_id"], "match_time": latest["match_time"],
        "self_kungfu_id": latest["kungfu_id"], "self_icon_id": latest["kungfu_id"],
        "team_ready": False, "teammates": [], "equipment_state": "unknown", "weapon_name": None,
        "weapon_quality": None, "weapon_icon": None, "missing_reasons": {"weapon": reason}}


class RankingPersonalHistoryService:
    def __init__(self, history_repo, request, clock=time.time, *, deadline_seconds=15):
        self.history_repo, self.request, self.clock = history_repo, request, clock
        if not 0 < deadline_seconds <= 15:
            raise ValueError("invalid_personal_history_deadline")
        self.deadline_seconds = deadline_seconds
        self.cooldown_until = 0.0  # Wall-clock deadline, shared across ranking rounds.
        self._slot = None
        self._owners = set()

    @staticmethod
    def _unknown(reason):
        reason = reason if reason in _REASONS else "personal_history_unavailable"
        return {"status": "unknown", "found": False, "kungfu": None, "kungfu_id": None,
                "reason": reason, "kungfu_unknown_reason": reason}

    def _remember_cooldown(self, context, reason, delay):
        """Publish only normalized seconds and an absolute Unix stop deadline."""
        now = self.clock()
        existing = context.get("personal_history_cooldown_until")
        if not finite_time(existing) or not now <= existing <= now + 3600:
            existing = 0
        self.cooldown_until = max(self.cooldown_until, existing, now + delay)
        context.update(personal_history_stopped=True, personal_history_stop_reason=reason,
            personal_history_cooldown_until=self.cooldown_until,
            retry_after=max(1.0, self.cooldown_until - now))

    @staticmethod
    def _prefix(raw, scope, anchor):
        if isinstance(raw, dict):
            statuses = [raw.get(k) for k in ("code", "status_code", "http", "http_status")]
            if any(code in (401, 403) for code in statuses):
                raise ValueError("personal_history_auth_failure")
            if 429 in statuses:
                raise ValueError("personal_history_rate_limited")
        if (not isinstance(raw, dict) or type(raw.get("code")) is not int or raw["code"] != 0
                or raw.get("error") or any(raw.get(k) in (401, 403, 429)
                    for k in ("status_code", "http", "http_status"))):
            raise ValueError("personal_history_upstream_failure")
        if len(json.dumps(raw, ensure_ascii=False, allow_nan=False).encode("utf-8")) > 512 * 1024:
            raise ValueError("personal_history_scan_incomplete")
        rows = raw.get("data")
        if not isinstance(rows, list) or len(rows) > 50:
            raise ValueError("personal_history_invalid_response")
        start = max(scope["season_start"], anchor - 14 * 86400)
        previous, seen, prefix, wins = None, set(), [], []
        complete = False
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("personal_history_evidence_conflict")
            mid, stamp = positive(row.get("match_id")), row.get("start_time")
            if mid is None or not finite_time(stamp):
                raise ValueError("personal_history_evidence_conflict")
            key = (stamp, mid)
            if mid in seen or previous is not None and key > previous:
                raise ValueError("personal_history_evidence_conflict")
            previous = key; seen.add(mid)
            if stamp > anchor:
                continue
            if stamp < start:
                complete = True
                break
            # Never skip a bad in-window record to obtain an older winning vote.
            item = _KUNGFUS.get(row.get("kungfu"))
            if (type(row.get("won")) is not bool or positive(row.get("pvp_type")) != 3 or item is None
                    or row.get("hidden") is True or not isinstance(row.get("server"), str)
                    or not row["server"].strip() or not isinstance(row.get("zone"), str) or not row["zone"].strip()):
                raise ValueError("personal_history_evidence_conflict")
            score = row.get("total_mmr")
            if type(score) is not int or not 0 <= score <= 1000000:
                raise ValueError("personal_history_evidence_conflict")
            record = {"match_id": mid, "match_time": stamp, "kungfu_id": item.id,
                      "server": row["server"], "zone": row["zone"], "total_mmr": score, "won": row["won"]}
            prefix.append(record)
            if record["won"]:
                wins.append(record)
                if len(wins) == 10:
                    complete = True
                    break
        if not complete:
            raise ValueError("personal_history_scan_incomplete")
        if len(wins) < 3:
            raise ValueError("personal_history_insufficient_samples")
        return prefix, wins

    async def resolve(self, member, provenance, scope, anchor, request_context=None):
        try:
            validate_provenance(provenance)
            original = source_member(member)
            if not valid_scope(scope) or not finite_time(anchor) or not scope["season_start"] <= anchor <= self.clock():
                raise ValueError("invalid_personal_history_scope")
            if member.get("global_id") not in (None, "") or member.get("ranking_identity_evidence"):
                raise ValueError("personal_identity_authority_forbidden")
            expected = {**provenance["locator"], "rank": provenance["rank"], "score": provenance["score"]}
            if any(original[k] != expected[k] for k in original if k != "server"):
                raise ValueError("personal_locator_conflict")
            context = request_context if isinstance(request_context, dict) else {}
            if self.clock() < self.cooldown_until:
                self._remember_cooldown(context, "upstream_cooldown", min(3600.0,
                    max(1.0, self.cooldown_until - self.clock())))
                raise ValueError("personal_history_paused")
            if any(context.get(k) for k in ("auth", "rate_limited", "paused", "stopped", "personal_history_stopped")):
                raise ValueError("personal_history_paused")
            personal = context.setdefault("personal_history_budget", {"roles": 0})
            shared = context.setdefault("identity_bridge_budget", {"roles": 0, "calls": 0})
            if personal.get("roles", 0) >= 20 or shared.get("calls", 0) > 98:
                raise ValueError("personal_history_budget_exhausted")
            personal["roles"] = personal.get("roles", 0) + 1
            if self._slot is None:
                self._slot = asyncio.Semaphore(1)
            stopped = asyncio.Event()
            deadline = time.monotonic() + self.deadline_seconds
            owner = asyncio.create_task(self._owned(original, provenance, scope, anchor, context, shared, deadline, stopped))
            self._owners.add(owner)
            def completed(task):
                self._owners.discard(task)
                if not task.cancelled():
                    task.exception()
            owner.add_done_callback(completed)
            try:
                return await asyncio.wait_for(asyncio.shield(owner), timeout=self.deadline_seconds)
            except asyncio.TimeoutError:
                stopped.set()
                return self._unknown("personal_history_timeout")
            except asyncio.CancelledError:
                stopped.set()
                raise
        except asyncio.CancelledError:
            raise
        except ValueError as exc:
            return self._unknown(str(exc))
        except Exception:
            return self._unknown("personal_history_unavailable")

    async def _owned(self, original, provenance, scope, anchor, context, shared, deadline, stopped):
        async with self._slot:
            started = self.clock()
            def check():
                if stopped.is_set():
                    raise ValueError("personal_history_cancelled")
                if context.get("personal_history_stopped"):
                    raise ValueError("personal_history_paused")
                if self.clock() < self.cooldown_until:
                    self._remember_cooldown(context, "upstream_cooldown", min(3600.0,
                        max(1.0, self.cooldown_until - self.clock())))
                    raise ValueError("personal_history_paused")
                if time.monotonic() >= deadline:
                    raise ValueError("personal_history_timeout")
            def record_stop(value):
                reason = None
                delay = 300.0
                if isinstance(value, dict):
                    statuses = [value.get(k) for k in ("code", "status_code", "http", "http_status")]
                    if any(code in (401, 403, 429) for code in statuses):
                        limited = 429 in statuses
                        reason = "personal_history_rate_limited" if limited else "personal_history_auth_failure"
                        context["rate_limited" if limited else "auth"] = True
                        if limited:
                            delay = ranking_retry_after_seconds(value, wall_clock=self.clock)
                elif getattr(value, "code", None) == "upstream_cooldown":
                    reason = "upstream_cooldown"
                    delay = ranking_retry_after_seconds({"retry_after_seconds": getattr(value, "retry_after", None)},
                        wall_clock=self.clock)
                if reason is not None:
                    self._remember_cooldown(context, reason, delay)
                return reason
            async def observe():
                check()
                if shared.get("calls", 0) >= 100:
                    raise ValueError("personal_history_budget_exhausted")
                shared["calls"] = shared.get("calls", 0) + 1
                pending = asyncio.create_task(self.request("history", {
                    "global_role_id": provenance["history_sk01"], "size": 50, "cursor": 0}))
                try:
                    raw = await asyncio.wait_for(asyncio.shield(pending), max(0.001, deadline - time.monotonic()))
                except asyncio.TimeoutError:
                    stopped.set()
                    # Actual IO retains this owner permit even after caller timeout.
                    try:
                        late = await pending
                    except Exception as exc:
                        record_stop(exc)
                    else:
                        record_stop(late)
                    raise ValueError("personal_history_timeout")
                # Preserve stop signals even if the original caller left while
                # this actual transport owner was still finishing its request.
                stop_reason = record_stop(raw)
                if stop_reason is not None:
                    raise ValueError(stop_reason)
                check()
                prefix, wins = self._prefix(raw, scope, anchor)
                if (provenance["person_id"] is None or original["game_role_id"] is None
                        or original["server"] != provenance["locator"]["server"]):
                    head = prefix[0]
                    if (head["server"] != original["server"] or head["zone"] != original["zone"]
                            or head["total_mmr"] != original["score"] or head != wins[0]):
                        raise ValueError("personal_historical_server_unverified")
                latest = wins[0]
                check()
                if provenance["person_id"] is None:
                    # History belongs to the original ranking SK01, but the
                    # same-match equipment join still requires an account.
                    reason = "personal_weapon_account_missing"
                    weapon = {"status": "unknown", "reason": reason,
                              "fingerprint": digest({"reason": reason}),
                              "packet": unknown_packet(latest, reason)}
                else:
                    try:
                        weapon = await asyncio.wait_for(self.history_repo.read_self_weapon(
                            deepcopy(provenance), deepcopy(latest), deepcopy(scope), anchor),
                            max(0.001, deadline - time.monotonic()))
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        weapon = {"status": "unknown", "reason": "personal_weapon_read_failed",
                                  "fingerprint": digest({"reason": "personal_weapon_read_failed"}),
                                  "packet": unknown_packet(latest, "personal_weapon_read_failed")}
                check()
                if (not isinstance(weapon, dict) or not isinstance(weapon.get("packet"), dict)
                        or not isinstance(weapon.get("fingerprint"), str)):
                    raise ValueError("personal_weapon_invalid_response")
                return {"prefix": prefix, "wins": wins, "weapon": weapon,
                    "fingerprint": digest({"prefix": prefix, "weapon": weapon["fingerprint"],
                                           "packet": weapon["packet"]})}
            try:
                first = await observe()
                second = await observe()
                if first["fingerprint"] != second["fingerprint"]:
                    raise ValueError("personal_history_changed")
                wins, weapon = second["wins"], second["weapon"]
                kid, votes = Counter(row["kungfu_id"] for row in wins).most_common(1)[0]
                if votes < 3 or votes * 2 <= len(wins):
                    raise ValueError("personal_history_ambiguous_kungfu")
                finished = self.clock()
                proof = {"schema_version": 1, "source": SOURCE, "read_only": True,
                    "scope": deepcopy(scope), "anchor": anchor, "provenance": deepcopy(provenance),
                    "source_member": deepcopy(original), "observed_from": started, "observed_to": finished,
                    "evaluated_at": finished, "fingerprint": second["fingerprint"], "latest_win": deepcopy(wins[0]),
                    "packet_digest": digest(weapon["packet"])}
                evidence = {"algorithm": "personal_recent_wins_v1", "algorithm_version": 1,
                    "scope": deepcopy(scope), "window_start": max(scope["season_start"], anchor - 14 * 86400),
                    "window_end": anchor, "match_ids": [row["match_id"] for row in wins],
                    "sample_count": len(wins), "winning_count": votes, "observed_at": wins[0]["match_time"],
                    "observed_from": started, "observed_to": finished, "evaluated_at": finished,
                    "fingerprint": second["fingerprint"]}
                packet = deepcopy(weapon["packet"])
                result = {**original, "status": "ok", "found": True, "kungfu": KUNGFU_BY_ID[kid].name,
                    "kungfu_id": kid, "kungfu_source": SOURCE, "kungfu_selected_source": SOURCE,
                    "kungfu_freshness": "personal_history", "kungfu_acquisition": "history",
                    "kungfu_verified_at": None, "kungfu_publish_version": None, "kungfu_unknown_reason": None,
                    "classification_metadata_version": 1, "ranking_personal_history_evidence": proof,
                    "kungfu_history_evidence": evidence, "local_win_packet": packet,
                    "weapon_checked": packet["equipment_state"] in ("legendary", "purple"),
                    "teammates_checked": False, "equipment_status": "available" if
                        packet["equipment_state"] in ("legendary", "purple") and not packet["missing_reasons"] else "partial"}
                validate_personal_member(result, scope, finished)
                check()
                return result
            except asyncio.CancelledError:
                raise
            except ValueError as exc:
                if str(exc) in ("personal_history_auth_failure", "personal_history_rate_limited"):
                    context.update(personal_history_stopped=True, personal_history_stop_reason=str(exc))
                    context["auth" if str(exc) == "personal_history_auth_failure" else "rate_limited"] = True
                return self._unknown(str(exc))
            except Exception as exc:
                if record_stop(exc) == "upstream_cooldown":
                    return self._unknown("personal_history_paused")
                return self._unknown("personal_history_upstream_failure")
