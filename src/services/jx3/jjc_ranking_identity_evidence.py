"""Read-only evidence linking one ranking locator to a numeric match identity."""
import asyncio
from copy import deepcopy
import math
import time
from typing import Any, Dict, Optional

from src.domain.role_name import strip_server_suffix
from src.storage.mongo_repos.jjc_ranking_history_repo import (
    HistoryEvidenceError, connect_replay_player, evidence_digest,
    history_window, match_parts, numeric_id, player_global_id, player_locator, timestamp,
    validate_replay_consistency, replay_team_labels, inspect_detail_rosters,
)


def _locator(member):
    server = str(member.get("server") or "").strip()
    return {"server": server,
            "name": strip_server_suffix(member.get("name") or member.get("role_name"), server),
            "zone": str(member.get("zone") or "").strip(),
            "role_id": numeric_id(member.get("game_role_id") or member.get("role_id"))}


def _unknown(reason):
    return {"status": "unknown", "reason": reason}


def _business_data(raw):
    if (not isinstance(raw, dict) or raw.get("error") or type(raw.get("code")) is not int
            or raw.get("code") != 0 or any(raw.get(key) in (401, 403, 429)
                for key in ("status_code", "http", "http_status"))):
        raise HistoryEvidenceError("upstream_failure")
    return raw.get("data")


class RankingIdentityEvidenceService:
    """Never mutates identities, assigns aliases, or grants profile write access.

    ``request_context`` may carry the shared, per-ranking identity_bridge_budget.
    Raw indicator reuse is allowed only when its original request params match.
    """

    def __init__(self, history_repo, request=None, clock=time.time):
        self.history_repo, self.request, self.clock = history_repo, request, clock
        self._slot = None
        self._owners = set()

    @staticmethod
    def _check_gid(member, identity, gid, locator):
        known = numeric_id(member.get("global_id"))
        if member.get("global_id") not in (None, "") and known is None:
            raise HistoryEvidenceError("identity_conflict")
        if known is not None and known != gid:
            raise HistoryEvidenceError("identity_conflict")
        if identity and _locator(identity) == locator:
            known = numeric_id(identity.get("global_id"))
            if known is not None and known != gid:
                raise HistoryEvidenceError("identity_conflict")

    def _verified(self, member, identity, locator, scope, anchor, gid, kind, refs,
                  observed_from, observed_to, fingerprint, extra=None):
        self._check_gid(member, identity, gid, locator)
        evidence = {"global_id": gid, "scope": deepcopy(scope), "anchor": anchor,
                    "evidence_kind": kind, "source_locator": deepcopy(locator),
                    "match_ids": list(refs)[:3], "validated_at": self.clock(),
                    "observed_from": observed_from, "observed_to": observed_to,
                    "input_fingerprint": fingerprint}
        if extra:
            evidence.update(extra)
        result = {"status": "verified", "global_id": gid,
                  "ranking_identity_evidence": evidence}
        if evidence.get("classification_only"):
            result["classification_only"] = True
        if (not evidence.get("classification_only") and identity
                and numeric_id(identity.get("global_id")) == gid and identity.get("_id") is not None):
            result["canonical_identity_id"] = str(identity["_id"])
        return result

    def _local(self, member, identity, locator, scope, anchor, observation):
        if observation.get("status") != "ok":
            return _unknown(observation.get("reason") or "identity_evidence_read_failed")
        documents = observation.get("documents")
        if not isinstance(documents, list):
            return _unknown("identity_evidence_read_failed")
        ids, witnesses = set(), []
        historical_zones = set()
        zone_without_gid = False
        current_zone_missing = False
        incomplete = False
        start, end = history_window(scope, anchor)
        for document in documents:
            detail, replay = match_parts(document)
            complete = validate_replay_consistency(detail, replay, allow_incomplete=True)
            stamp = timestamp(detail.get("match_time"))
            mid = numeric_id(document.get("match_id"))
            if (stamp is None or not start <= stamp <= end or mid is None
                    or document.get("season_id") not in (None, "", scope["season_id"])):
                raise HistoryEvidenceError("evidence_conflict")
            for container in (detail, replay):
                raw_mid = container.get("match_id")
                # Official partial responses can report a zero metadata ID.
                # Keep their visible candidates, but never authorize from this
                # match, even if its player arrays happen to contain all six.
                if type(raw_mid) is int and raw_mid == 0 or isinstance(raw_mid, str) and raw_mid == "0":
                    complete = False
                elif raw_mid not in (None, "") and numeric_id(raw_mid) != mid:
                    raise HistoryEvidenceError("evidence_conflict")
            players = replay.get("players") or []
            numeric_gids = [player_global_id(p, replay=True) for p in players]
            known_gids = [gid for gid in numeric_gids if gid is not None]
            if len(known_gids) != len(set(known_gids)):
                raise HistoryEvidenceError("evidence_conflict")
            complete = complete and len(known_gids) == 6
            incomplete = incomplete or not complete
            # A partial replay can omit the target that is still explicitly
            # identified in detail. Keep that observed original locator/G in
            # the same uniqueness constraint, without treating it as a witness.
            for _, _, detail_player in inspect_detail_rosters(detail)[0]:
                if (numeric_id(detail_player.get("role_id")) == locator["role_id"]
                        and player_locator(detail_player)[0] == locator["server"]):
                    detail_gid = player_global_id(detail_player)
                    if detail_gid is not None:
                        ids.add(detail_gid)
                    if (detail_player.get("zone") not in (None, "")
                            and str(detail_player["zone"]).strip() != locator["zone"]):
                        historical_zones.add(str(detail_player["zone"]).strip())
                        if detail_gid is None:
                            # A uniquely connected replay G can identify this
                            # visible target, even when detail omits that G.
                            connected = False
                            for candidate in players:
                                candidate_gid = player_global_id(candidate, replay=True)
                                if candidate_gid is None:
                                    continue
                                connection = connect_replay_player(
                                    detail, candidate, candidate_gid, allow_incomplete=True)
                                if connection and connection[1] is detail_player:
                                    ids.add(candidate_gid)
                                    connected = True
                            zone_without_gid = zone_without_gid or not connected
            matched = [p for p in players if numeric_id(p.get("role_id")) == locator["role_id"]]
            if sum(player_locator(p)[0] == locator["server"] for p in matched) > 1:
                raise HistoryEvidenceError("evidence_conflict")
            for player in matched:
                server, name = player_locator(player)
                # Local IDs are not allowed to establish a cross-server alias.
                if server != locator["server"]:
                    continue
                gid = player_global_id(player, replay=True)
                # Every visible original role/server candidate participates in
                # uniqueness, even when either roster is partial. Missing rows
                # supply no proof and do not invent additional identities.
                if gid is not None:
                    ids.add(gid)
                connection = connect_replay_player(detail, player, gid, allow_incomplete=True)
                detail_player = connection[1] if connection else {}
                # A missing replay G must not erase a G explicitly present on
                # the uniquely connected same-match detail row. This remains a
                # candidate constraint, never an incomplete match's witness.
                detail_gid = player_global_id(detail_player)
                if detail_gid is not None:
                    ids.add(detail_gid)
                zones = {str(value).strip() for value in (player.get("zone"), detail_player.get("zone"))
                         if value not in (None, "")}
                if len(zones) > 1:
                    raise HistoryEvidenceError("evidence_conflict")
                if zones and zones != {locator["zone"]}:
                    historical_zones.update(zones)
                    zone_without_gid = zone_without_gid or gid is None and detail_gid is None
                if gid is None:
                    incomplete = True
                    continue
                if complete and zones != {locator["zone"]}:
                    current_zone_missing = current_zone_missing or not zones
                    continue
                if complete and name == locator["name"]:
                    connect_replay_player(detail, player, gid)
                    witnesses.append((gid, document.get("match_id")))
        if len(ids) > 1:
            return _unknown("identity_ambiguous")
        if zone_without_gid or current_zone_missing:
            return _unknown("identity_zone_unverified")
        if not witnesses:
            if historical_zones:
                return _unknown("identity_zone_unverified")
            return _unknown("evidence_incomplete" if incomplete else "identity_unresolved")
        gid = witnesses[0][0]
        return self._verified(member, identity, locator, scope, anchor, gid, "local_replay_locator",
            [mid for witness_gid, mid in witnesses if witness_gid == gid],
            observation.get("observed_from"), observation.get("observed_to"), observation.get("fingerprint"),
            {"classification_only": True} if historical_zones else None)

    async def resolve(self, member, identity, scope, anchor, allow_remote=False, request_context=None):
        try:
            history_window(scope, anchor)
            locator = _locator(member)
            if not all(locator.values()):
                return _unknown("identity_locator_missing")
            # A stored flag alone is not proof. Replaying B's original witness also
            # validates a formerly strict A identity without another upstream call.
            observation = await self.history_repo.read_identity_candidates(locator, scope, anchor)
            local = self._local(member, identity, locator, scope, anchor, observation)
            if local["status"] == "verified":
                return local
            if local.get("reason") not in ("identity_unresolved", "identity_locator_missing"):
                return local
            if not allow_remote or self.request is None:
                return local
            context = request_context if isinstance(request_context, dict) else {}
            budget = context.setdefault("identity_bridge_budget", {"roles": 0, "calls": 0})
            if budget.get("roles", 0) >= 20 or budget.get("calls", 0) >= 100:
                return _unknown("identity_probe_deferred")
            budget["roles"] = budget.get("roles", 0) + 1
            if self._slot is None:
                self._slot = asyncio.Semaphore(1)
            deadline = time.monotonic() + 15
            stopped = asyncio.Event()
            owner = asyncio.create_task(self._remote_owned(member, identity, locator, scope,
                anchor, context, budget, deadline, stopped))
            self._owners.add(owner)
            def completed(task):
                self._owners.discard(task)
                if not task.cancelled():
                    task.exception()
            owner.add_done_callback(completed)
            try:
                return await asyncio.wait_for(asyncio.shield(owner), timeout=15)
            except asyncio.TimeoutError:
                stopped.set()
                return _unknown("identity_probe_timeout")
            except asyncio.CancelledError:
                stopped.set()
                raise
        except asyncio.CancelledError:
            raise
        except HistoryEvidenceError as exc:
            return _unknown(str(exc))
        except Exception:
            return _unknown("identity_evidence_read_failed")

    async def _remote_owned(self, member, identity, locator, scope, anchor, context, budget, deadline, stopped):
        async with self._slot:
            calls = 0
            started = self.clock()
            async def request(endpoint, params):
                nonlocal calls
                if stopped.is_set():
                    raise HistoryEvidenceError("identity_probe_cancelled")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise HistoryEvidenceError("identity_probe_timeout")
                if calls >= 5 or budget.get("calls", 0) >= 100:
                    raise HistoryEvidenceError("identity_probe_deferred")
                calls += 1
                budget["calls"] = budget.get("calls", 0) + 1
                pending = asyncio.create_task(self.request(endpoint, deepcopy(params)))
                try:
                    return await asyncio.wait_for(asyncio.shield(pending), timeout=remaining)
                except asyncio.TimeoutError:
                    # Caller can leave, but this owner keeps its permit until the
                    # actual operation has ended. No late result is published.
                    try:
                        await pending
                    except Exception:
                        pass
                    raise HistoryEvidenceError("identity_probe_timeout")

            try:
                indicator_params = {k: locator[k] for k in ("role_id", "zone", "server")}
                reused = context.get("indicator")
                if (isinstance(reused, dict) and reused.get("params") == indicator_params
                        and isinstance(reused.get("response"), dict)):
                    indicator = reused["response"]
                else:
                    indicator = await request("indicator", indicator_params)
                data = _business_data(indicator)
                info = data.get("role_info") if isinstance(data, dict) else None
                if not isinstance(info, dict):
                    raise HistoryEvidenceError("identity_unresolved")
                actual = {"role_id": numeric_id(info.get("role_id")),
                          "zone": str(info.get("zone") or "").strip(),
                          "server": str(info.get("server") or "").strip(),
                          "name": strip_server_suffix(info.get("name"), info.get("server"))}
                if actual != locator:
                    raise HistoryEvidenceError("identity_conflict")
                sk01 = info.get("global_role_id")
                if not isinstance(sk01, str) or not sk01.startswith("SK01-") or len(sk01) > 256:
                    raise HistoryEvidenceError("identity_unresolved")
                if member.get("global_role_id") not in (None, "", sk01):
                    raise HistoryEvidenceError("identity_conflict")
                history = await request("history", {"global_role_id": sk01, "size": 10, "cursor": 0})
                entries = _business_data(history)
                if not isinstance(entries, list):
                    raise HistoryEvidenceError("identity_unresolved")
                start, end = history_window(scope, anchor)
                selected, seen = [], set()
                for entry in entries[:10]:
                    if not isinstance(entry, dict):
                        raise HistoryEvidenceError("evidence_conflict")
                    mid = numeric_id(entry.get("match_id"))
                    stamp = timestamp(entry.get("start_time", entry.get("match_time")))
                    if (mid is None or stamp is None or not start <= stamp <= end
                            or numeric_id(entry.get("pvp_type")) != "3"):
                        continue
                    if mid in seen:
                        raise HistoryEvidenceError("evidence_conflict")
                    seen.add(mid)
                    selected.append((int(mid), stamp))
                    if len(selected) == 3:
                        break
                sets, witnesses, response_digests, refs = [], [], [], []
                for mid, stamp in selected:
                    replay_response = await request("replay", {"match_id": mid})
                    replay = _business_data(replay_response)
                    players = replay.get("players") if isinstance(replay, dict) else None
                    if (not isinstance(players, list) or len(players) != 6
                            or any(not isinstance(p, dict) for p in players)):
                        raise HistoryEvidenceError("evidence_conflict")
                    if replay.get("match_id") not in (None, "") and numeric_id(replay["match_id"]) != str(mid):
                        raise HistoryEvidenceError("evidence_conflict")
                    gids = [player_global_id(p, replay=True) for p in players]
                    if any(gid is None for gid in gids) or len(set(gids)) != 6:
                        raise HistoryEvidenceError("evidence_conflict")
                    # History explicitly declares 3v3; six distinct replay players
                    # give the full roster. Explicit replay type/team contradictions
                    # are still rejected, missing fields are never fabricated.
                    declared = [replay[k] for k in ("pvp_type", "match_type") if replay.get(k) not in (None, "")]
                    if any(numeric_id(value) != "3" for value in declared):
                        raise HistoryEvidenceError("evidence_conflict")
                    teams = replay_team_labels(players)
                    if any(value is not None for value in teams):
                        if any(value is None for value in teams) or len(set(map(str, teams))) != 2:
                            raise HistoryEvidenceError("evidence_conflict")
                        if sorted(teams.count(value) for value in set(teams)) != [3, 3]:
                            raise HistoryEvidenceError("evidence_conflict")
                    for player, gid in zip(players, gids):
                        if (numeric_id(player.get("role_id")) == locator["role_id"]
                                and player_locator(player) == (locator["server"], locator["name"])
                                and player.get("zone") in (None, "", locator["zone"])):
                            witnesses.append(gid)
                    sets.append(set(gids)); refs.append(mid)
                    response_digests.append(evidence_digest(replay))
                if witnesses:
                    if len(set(witnesses)) != 1:
                        raise HistoryEvidenceError("identity_ambiguous")
                    gid = witnesses[0]
                    if any(gid not in roster for roster in sets):
                        raise HistoryEvidenceError("identity_conflict")
                    kind = "history_replay_locator"
                elif len(sets) == 3:
                    common = set.intersection(*sets)
                    if len(common) != 1:
                        raise HistoryEvidenceError("identity_ambiguous")
                    gid = next(iter(common)); kind = "history_replay_intersection"
                else:
                    raise HistoryEvidenceError("identity_unresolved")
                if time.monotonic() >= deadline:
                    raise HistoryEvidenceError("identity_probe_timeout")
                return self._verified(member, identity, locator, scope, anchor, gid, kind, refs,
                    started, self.clock(), evidence_digest({"indicator": indicator,
                        "history": history, "replays": response_digests}),
                    {"requested_history_sk01": sk01,
                     "replay_roster_digests": [evidence_digest(sorted(roster)) for roster in sets]})
            except asyncio.CancelledError:
                raise
            except HistoryEvidenceError as exc:
                return _unknown(str(exc))
            except Exception:
                return _unknown("upstream_failure")
