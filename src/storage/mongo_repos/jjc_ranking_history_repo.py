"""Bounded observations of authoritative match documents for ranking fallbacks.

No indexes, identities, projections, caches or queue records are written here.
Two identical observations are deliberately weaker than a database snapshot.
"""
import asyncio
from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import json
import math
import time
from typing import Any, Dict, List, Optional, Tuple

from bson import BSON, ObjectId

from src.domain.kungfu_catalog import KUNGFU_BY_ID
from src.domain.role_name import split_display_name
from src.infra.mongo import get_db


SORT = [("data.detail.match_time", -1), ("match_id", -1), ("_id", -1)]
PROJECTION = {"_id": 1, "match_id": 1, "season_id": 1,
              "data.detail.match_id": 1, "data.detail.match_time": 1,
              "data.detail.basic_info.type": 1, "data.detail.basic_info.match_type": 1,
              "data.detail.basic_info.pvp_type": 1, "data.detail.match_type": 1,
              "data.detail.pvp_type": 1, "data.replay.code": 1,
              "data.replay.data.match_id": 1, "data.replay.data.pvp_type": 1,
              "data.replay.data.match_type": 1}
for _team in ("team1", "team2"):
    PROJECTION["data.detail." + _team + ".won"] = 1
    for _field in ("server", "zone", "role_name", "person_name", "role_id",
                   "global_id", "globalId", "kungfu", "kungfu_id"):
        PROJECTION["data.detail." + _team + ".players_info." + _field] = 1
for _field in ("role_id", "global_role_id", "global_id", "globalId", "role_name",
               "server", "zone", "kungfu_id", "team", "team_id", "teamId"):
    PROJECTION["data.replay.data.players." + _field] = 1


class HistoryEvidenceError(ValueError):
    pass


def numeric_id(value: Any) -> Optional[str]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value) if 0 < value <= 9223372036854775807 else None
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 19:
        number = int(value)
        return str(number) if 0 < number <= 9223372036854775807 else None
    return None


def timestamp(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value > 0 else None


def evidence_digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False, default=str).encode("utf-8")).hexdigest()


def history_window(scope: Dict[str, Any], anchor: Any) -> Tuple[float, float]:
    end, season = timestamp(anchor), timestamp(scope.get("season_start"))
    if (end is None or season is None or season > end or type(scope.get("pvp_type")) is not int
            or scope.get("pvp_type") != 3 or not isinstance(scope.get("season_id"), str)
            or not 0 < len(scope["season_id"]) <= 256
            or type(scope.get("algorithm_version")) is not int or scope["algorithm_version"] <= 0):
        raise HistoryEvidenceError("invalid_history_scope")
    return max(season, end - 14 * 86400), end


def match_parts(document: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    data = document.get("data")
    if not isinstance(data, dict):
        raise HistoryEvidenceError("evidence_conflict")
    detail, replay = data.get("detail"), data.get("replay")
    if not isinstance(detail, dict) or not isinstance(replay, dict):
        raise HistoryEvidenceError("evidence_conflict")
    if replay.get("code") not in (None, 0):
        raise HistoryEvidenceError("evidence_conflict")
    payload = replay.get("data", replay)
    if not isinstance(payload, dict):
        raise HistoryEvidenceError("evidence_conflict")
    return detail, payload


def player_global_id(player: Dict[str, Any], *, replay: bool = False) -> Optional[str]:
    fields = ("global_role_id", "global_id", "globalId") if replay else ("global_id", "globalId")
    values = set()
    for field in fields:
        raw = player.get(field)
        if raw in (None, ""):
            continue
        normalized = numeric_id(raw)
        if normalized is None:
            raise HistoryEvidenceError("evidence_conflict")
        values.add(normalized)
    if len(values) > 1:
        raise HistoryEvidenceError("evidence_conflict")
    return next(iter(values), None)


def player_locator(player: Dict[str, Any]) -> Tuple[str, str]:
    return split_display_name(player.get("role_name") or player.get("name"), player.get("server") or "")


def inspect_detail_rosters(detail: Dict[str, Any]) -> Tuple[
        List[Tuple[str, Dict[str, Any], Dict[str, Any]]], bool]:
    """Return (visible side/team/player rows, complete 3+3 with declared 3v3).

    Missing teams, rows or mode declarations make the evidence incomplete.
    Malformed/excess rows and explicit non-3v3 declarations raise conflict.
    """
    rows = []
    complete = True
    for side in ("team1", "team2"):
        team = detail.get(side)
        if team is None:
            complete = False
            continue
        if not isinstance(team, dict):
            raise HistoryEvidenceError("evidence_conflict")
        players = team.get("players_info")
        if players is None:
            complete = False
            continue
        if not isinstance(players, list) or len(players) > 3 or any(not isinstance(p, dict) for p in players):
            raise HistoryEvidenceError("evidence_conflict")
        complete = complete and len(players) == 3
        rows.extend((side, team, player) for player in players)
    basic = detail.get("basic_info")
    if basic is not None and not isinstance(basic, dict):
        raise HistoryEvidenceError("evidence_conflict")
    declared = [container.get(field) for container in (detail, basic) if isinstance(container, dict)
                for field in ("type", "match_type", "pvp_type") if container.get(field) not in (None, "")]
    if any(numeric_id(value) != "3" for value in declared):
        raise HistoryEvidenceError("evidence_conflict")
    return rows, complete and bool(declared)


def detail_rosters(detail: Dict[str, Any]) -> List[Tuple[str, Dict[str, Any], Dict[str, Any]]]:
    rows, complete = inspect_detail_rosters(detail)
    if not complete:
        raise HistoryEvidenceError("evidence_incomplete")
    return rows


def connect_replay_player(detail: Dict[str, Any], replay_player: Dict[str, Any],
                          global_id: Optional[str], *, allow_incomplete: bool = False
                          ) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """Join only inside one match using its observed IDs and locator.

    In incomplete mode a missing numeric G is allowed, absent matching rows
    return None, and only comparable locator/zone fields are checked. Explicit
    contradictions always raise evidence_conflict. Strict mode requires a
    complete detail roster and exactly one fully matching locator.
    """
    rows = inspect_detail_rosters(detail)[0] if allow_incomplete else detail_rosters(detail)
    rid = numeric_id(replay_player.get("role_id"))
    replay_server, replay_name = player_locator(replay_player)
    strong = []
    names = []
    for index, (_, _, player) in enumerate(rows):
        gid = player_global_id(player)
        detail_server, _ = player_locator(player)
        same_local_scope = not (detail_server and replay_server and detail_server != replay_server)
        if ((gid and global_id and gid == global_id)
                or (rid and same_local_scope and numeric_id(player.get("role_id")) == rid)):
            strong.append(index)
        if player_locator(player) == (replay_server, replay_name) and replay_server and replay_name:
            names.append(index)
    if len(strong) > 1 or len(names) > 1:
        raise HistoryEvidenceError("evidence_conflict")
    if strong and names and strong[0] != names[0]:
        raise HistoryEvidenceError("evidence_conflict")
    candidates = strong or names
    if len(candidates) != 1:
        if allow_incomplete:
            return None
        raise HistoryEvidenceError("evidence_conflict")
    _, team, player = rows[candidates[0]]
    gid = player_global_id(player)
    detail_rid = numeric_id(player.get("role_id"))
    detail_server, detail_name = player_locator(player)
    locator_conflict = ((detail_server and replay_server and detail_server != replay_server)
                        or (detail_name and replay_name and detail_name != replay_name))
    if ((gid and global_id and gid != global_id) or (rid and detail_rid and rid != detail_rid)
            or (locator_conflict if allow_incomplete else
                (detail_server, detail_name) != (replay_server, replay_name))):
        raise HistoryEvidenceError("evidence_conflict")
    if (allow_incomplete and player.get("zone") not in (None, "")
            and replay_player.get("zone") not in (None, "")
            and str(player["zone"]).strip() != str(replay_player["zone"]).strip()):
        raise HistoryEvidenceError("evidence_conflict")
    return team, player


def replay_team_labels(players):
    """Read explicit sides without treating a shared descriptive team name as one.

    Production replay rows can repeat the same nonnumeric team name for all six
    players. That field is not a side declaration; detail remains authoritative.
    Explicit side IDs and differing labels still require a consistent partition.
    """
    descriptions = [player.get("team") for player in players]
    if (not any(player.get(key) not in (None, "") for player in players for key in ("team_id", "teamId"))
            and all(isinstance(value, str) and value.strip() and not value.isdecimal() for value in descriptions)
            and len(set(descriptions)) == 1):
        return [None] * len(players)
    labels = []
    for player in players:
        values = {str(player[key]) for key in ("team", "team_id", "teamId")
                  if player.get(key) not in (None, "")}
        if len(values) > 1:
            raise HistoryEvidenceError("evidence_conflict")
        labels.append(next(iter(values), None))
    return labels


def validate_replay_consistency(detail: Dict[str, Any], replay: Dict[str, Any], *,
                                allow_incomplete: bool = False) -> bool:
    """Reject explicit raw type, identity or team contradictions within one match.

    Missing optional replay fields do not fabricate new requirements. Team labels
    are compared as partitions, without assuming the vendor's numbering scheme.
    Return roster completeness; incomplete mode checks every visible row but
    permits absence. Strict mode raises evidence_incomplete for missing rows.
    Callers must separately require the target's numeric G and locator proof.
    """
    declared = [replay[key] for key in ("pvp_type", "match_type")
                if replay.get(key) not in (None, "")]
    if any(numeric_id(value) != "3" for value in declared):
        raise HistoryEvidenceError("evidence_conflict")
    rows, detail_complete = inspect_detail_rosters(detail)
    players = replay.get("players")
    if players is None:
        players = []
    if not isinstance(players, list) or len(players) > 6 or any(not isinstance(p, dict) for p in players):
        raise HistoryEvidenceError("evidence_conflict")
    gids = [player_global_id(p, replay=True) for p in players]
    known = [gid for gid in gids if gid is not None]
    if len(set(known)) != len(known):
        raise HistoryEvidenceError("evidence_conflict")
    # Validate every visible strong ID, even on rows that cannot authorize a
    # locator. Partial responses must not hide an already observed conflict.
    detail_gids = [player_global_id(player) for _, _, player in rows]
    known_detail = [gid for gid in detail_gids if gid is not None]
    if len(set(known_detail)) != len(known_detail):
        raise HistoryEvidenceError("evidence_conflict")
    for player in players + [row[2] for row in rows]:
        raw_role_id = player.get("role_id")
        # The vendor uses integer/string zero for an unavailable local ID.
        # This says nothing about a separately present numeric global ID.
        unavailable = (raw_role_id in (None, "") or type(raw_role_id) is int and raw_role_id == 0
                       or isinstance(raw_role_id, str) and raw_role_id == "0")
        if not unavailable and numeric_id(raw_role_id) is None:
            raise HistoryEvidenceError("evidence_conflict")
    for roster in (players, [row[2] for row in rows]):
        local_ids = [(numeric_id(player.get("role_id")), player_locator(player)[0]) for player in roster]
        stated = [pair for pair in local_ids if all(pair)]
        if len(set(stated)) != len(stated):
            raise HistoryEvidenceError("evidence_conflict")
    labels = replay_team_labels(players)
    connections = []
    partial_join = allow_incomplete or not detail_complete or len(players) != 6
    if partial_join:
        for player, gid in zip(players, gids):
            connection = connect_replay_player(detail, player, gid, allow_incomplete=True)
            if connection is None and detail_complete:
                # With all detail rows available, a fully stated locator has
                # nowhere to be absent. Missing locator fields remain incomplete.
                server, name = player_locator(player)
                if server and name:
                    raise HistoryEvidenceError("evidence_conflict")
            connections.append(connection)
    if any(label is not None for label in labels):
        known_labels = [label for label in labels if label is not None]
        if len(set(known_labels)) > 2 or any(known_labels.count(label) > 3 for label in set(known_labels)):
            raise HistoryEvidenceError("evidence_conflict")
        if len(players) == 6 and (
                any(label is None for label in labels) or len(set(labels)) != 2
                or sorted(labels.count(label) for label in set(labels)) != [3, 3]):
            raise HistoryEvidenceError("evidence_conflict")
        sides = {}
        for index, (player, gid, label) in enumerate(zip(players, gids, labels)):
            if partial_join:
                connection = connections[index]
                if connection is None or label is None:
                    continue
                team, _ = connection
            elif gid is None:
                raise HistoryEvidenceError("evidence_conflict")
            else:
                team, _ = connect_replay_player(detail, player, gid)
            side = "team1" if team is detail.get("team1") else "team2"
            sides.setdefault(label, set()).add(side)
        if (any(len(value) != 1 for value in sides.values())
                or len({next(iter(value)) for value in sides.values()}) != len(sides)):
            raise HistoryEvidenceError("evidence_conflict")
    complete = detail_complete and len(players) == 6
    if not allow_incomplete and not complete:
        raise HistoryEvidenceError("evidence_incomplete")
    return complete


def winning_sample(document: Dict[str, Any], global_id: str, scope: Dict[str, Any],
                   start: float, end: float) -> Optional[Dict[str, Any]]:
    """Sample one independently verified target without inventing missing peers.

    Visible contradictions invalidate the observation. A partial roster can
    supply a vote only when this target's same-match identity, victory and
    kungfu are all known. Missing target data never means an excluded loss.
    """
    detail, replay = match_parts(document)
    mid = numeric_id(document.get("match_id"))
    stamp = timestamp(detail.get("match_time"))
    if mid is None or stamp is None or not start <= stamp <= end:
        raise HistoryEvidenceError("evidence_conflict")
    for container in (detail, replay):
        if container.get("match_id") not in (None, "") and numeric_id(container["match_id"]) != mid:
            raise HistoryEvidenceError("evidence_conflict")
    if document.get("season_id") not in (None, "", scope["season_id"]):
        raise HistoryEvidenceError("evidence_conflict")
    validate_replay_consistency(detail, replay, allow_incomplete=True)
    # An explicit mode declaration is required independently of player counts.
    # The shared validator already rejects every present contradictory value.
    basic = detail.get("basic_info") or {}
    declared = [container.get(field) for container in (detail, basic)
                for field in ("type", "match_type", "pvp_type") if container.get(field) not in (None, "")]
    declared.extend(replay.get(field) for field in ("match_type", "pvp_type")
                    if replay.get(field) not in (None, ""))
    if not declared:
        raise HistoryEvidenceError("evidence_incomplete")
    teams = [detail[side] for side in ("team1", "team2") if isinstance(detail.get(side), dict)]
    if any("won" in team and type(team["won"]) is not bool for team in teams):
        raise HistoryEvidenceError("evidence_conflict")
    if sum(team.get("won") is True for team in teams) > 1:
        raise HistoryEvidenceError("evidence_conflict")
    players = replay.get("players") or []
    targets = [p for p in players if player_global_id(p, replay=True) == global_id]
    if not targets:
        raise HistoryEvidenceError("evidence_incomplete")
    if len(targets) != 1:
        raise HistoryEvidenceError("evidence_conflict")
    connection = connect_replay_player(detail, targets[0], global_id, allow_incomplete=True)
    if connection is None:
        raise HistoryEvidenceError("evidence_incomplete")
    team, player = connection
    if "won" not in team:
        raise HistoryEvidenceError("evidence_incomplete")
    kid = numeric_id(player.get("kungfu_id"))
    replay_kid = targets[0].get("kungfu_id")
    known_replay_kid = numeric_id(replay_kid)
    if kid and known_replay_kid and kid != known_replay_kid:
        raise HistoryEvidenceError("evidence_conflict")
    if team["won"] is False:
        return None
    spec = KUNGFU_BY_ID.get(int(kid)) if kid else None
    raw_name = player.get("kungfu")
    if (spec is None or not isinstance(raw_name, str)
            or raw_name.strip() not in (spec.name, spec.pinyin)):
        raise HistoryEvidenceError("evidence_conflict")
    if replay_kid not in (None, "") and numeric_id(replay_kid) != kid:
        raise HistoryEvidenceError("evidence_conflict")
    roster_complete = (len(players) == 6 and len(teams) == 2
                       and all(isinstance(team.get("players_info"), list)
                               and len(team["players_info"]) == 3 for team in teams))
    return {"match_id": int(mid), "match_time": stamp, "kungfu": spec.name,
            "kungfu_id": spec.id, "roster_complete": roster_complete,
            "match_locator": {"server": player.get("server"),
                "name": player_locator(player)[1], "role_id": numeric_id(targets[0].get("role_id"))}}


def _source_key(document: Dict[str, Any]) -> Tuple[float, int, str]:
    detail = (document.get("data") or {}).get("detail") or {}
    stamp = timestamp(detail.get("match_time"))
    mid = document.get("match_id")
    doc_id = document.get("_id")
    if (stamp is None or not isinstance(mid, int) or isinstance(mid, bool) or numeric_id(mid) is None
            or not isinstance(doc_id, (str, ObjectId))):
        raise HistoryEvidenceError("source_order_invalid")
    return stamp, int(mid), str(doc_id)


@dataclass
class JjcRankingHistoryRepo:
    db: Any = None
    max_candidates: int = 200
    max_bytes: int = 512 * 1024
    max_identity_candidates: int = 2000
    max_identity_bytes: int = 4 * 1024 * 1024
    deadline_seconds: float = 6.0
    clock: Any = time.time
    _slot: Any = field(default=None, init=False, repr=False)

    def _database(self):
        return self.db if self.db is not None else get_db()

    def _cursor(self, query):
        return (self._database().jjc_match_detail.find(query, PROJECTION)
                .sort(SORT).max_time_ms(1500).batch_size(16))

    @staticmethod
    async def _close(cursors):
        for cursor in cursors:
            close = getattr(cursor, "close", None)
            if close is not None:
                try:
                    await close()
                except Exception:
                    # Closing a failed read cannot turn it into a successful observation.
                    pass

    async def _double(self, observe, *, changed_reason):
        started = self.clock()
        for _ in range(2):
            first = await observe()
            second = await observe()
            if first["fingerprint"] == second["fingerprint"]:
                return {**second, "status": "ok", "observed_from": started,
                        "observed_to": self.clock()}
        return {"status": "unknown", "reason": changed_reason}

    async def _owned_double(self, observe, *, changed_reason):
        if self._slot is None:
            self._slot = asyncio.Semaphore(2)
        async with self._slot:
            return await self._double(observe, changed_reason=changed_reason)

    async def read_identity_candidates(self, locator, scope, anchor):
        try:
            start, end = history_window(scope, anchor)
            rid = numeric_id(locator.get("game_role_id") or locator.get("role_id"))
            if rid is None:
                return {"status": "unknown", "reason": "identity_locator_missing"}
            query = {"data.replay.data.players.role_id": {"$in": [rid, int(rid)]},
                     "data.detail.match_time": {"$gte": start, "$lte": end}}

            async def observe():
                cursor = self._cursor(query)
                documents, size = [], 0
                try:
                    async for doc in cursor:
                        size += len(BSON.encode(doc))
                        if len(documents) >= self.max_identity_candidates or size > self.max_identity_bytes:
                            raise HistoryEvidenceError("candidate_scan_incomplete")
                        documents.append(deepcopy(doc))
                finally:
                    await self._close([cursor])
                # Reaching the exact limit is conservative: do not claim exhaustion.
                if len(documents) == self.max_identity_candidates:
                    raise HistoryEvidenceError("candidate_scan_incomplete")
                return {"documents": documents, "fingerprint": evidence_digest(documents),
                        "window_start": start, "window_end": end}

            return await asyncio.wait_for(self._owned_double(observe, changed_reason="identity_evidence_changed"),
                                          timeout=self.deadline_seconds)
        except asyncio.CancelledError:
            raise
        except asyncio.TimeoutError:
            return {"status": "unknown", "reason": "identity_evidence_timeout"}
        except HistoryEvidenceError as exc:
            return {"status": "unknown", "reason": str(exc)}
        except Exception:
            return {"status": "unknown", "reason": "identity_evidence_read_failed"}

    async def _recent_observation(self, global_id, scope, start, end):
        values = [global_id, int(global_id)]
        paths = ("data.detail.team1.players_info.global_id",
                 "data.detail.team2.players_info.global_id", "data.replay.data.players.global_role_id")
        cursors, iterators = [], []
        heads = [None, None, None]
        previous_keys = [None, None, None]
        observed, by_document, by_match = [], {}, {}
        size = 0
        document_id_type = None

        async def advance(index):
            nonlocal size, document_id_type
            try:
                doc = await iterators[index].__anext__()
            except StopAsyncIteration:
                heads[index] = None
                return
            key = _source_key(doc)
            if previous_keys[index] is not None and key > previous_keys[index]:
                raise HistoryEvidenceError("source_order_invalid")
            previous_keys[index] = key
            kind = type(doc["_id"])
            if document_id_type is not None and kind is not document_id_type:
                raise HistoryEvidenceError("source_order_invalid")
            document_id_type = kind
            doc_key = str(doc["_id"])
            digest = evidence_digest(doc)
            if doc_key in by_document and by_document[doc_key] != digest:
                raise HistoryEvidenceError("evidence_conflict")
            if doc_key not in by_document:
                size += len(BSON.encode(doc))
                if len(by_document) >= self.max_candidates or size > self.max_bytes:
                    raise HistoryEvidenceError("history_scan_incomplete")
                by_document[doc_key] = digest
                observed.append({"key": key, "document_id": doc_key, "digest": digest})
            heads[index] = (key, doc)

        samples = []
        try:
            for path in paths:
                cursor = self._cursor({path: {"$in": values},
                    "data.detail.match_time": {"$gte": start, "$lte": end}})
                cursors.append(cursor)
                iterators.append(cursor.__aiter__())
            for index in range(3):
                await advance(index)
            while any(head is not None for head in heads):
                index = max((i for i in range(3) if heads[i] is not None), key=lambda i: heads[i][0])
                key, doc = heads[index]
                mid = doc["match_id"]
                semantic = evidence_digest({"match_id": mid, "data": doc.get("data"), "season_id": doc.get("season_id")})
                if mid in by_match and by_match[mid] != semantic:
                    raise HistoryEvidenceError("evidence_conflict")
                if mid not in by_match:
                    by_match[mid] = semantic
                    sample = winning_sample(doc, global_id, scope, start, end)
                    if sample is not None:
                        samples.append(sample)
                await advance(index)
                if len(samples) >= 10:
                    threshold = key
                    # Complete every copy at the same match/time boundary even
                    # when its document ID sorts below the winning witness.
                    if all(head is None or head[0][:2] < threshold[:2] for head in heads):
                        break
            boundaries = [head[0] if head is not None else None for head in heads]
            verified = []
            if samples:
                selected_ids = [sample["match_id"] for sample in samples[:10]]
                verification = self._cursor({"match_id": {"$in": selected_ids}}).limit(21)
                cursors.append(verification)
                found = set()
                async for doc in verification:
                    if len(verified) >= 20:
                        raise HistoryEvidenceError("history_scan_incomplete")
                    mid = doc.get("match_id")
                    semantic = evidence_digest({"match_id": mid, "data": doc.get("data"),
                                                "season_id": doc.get("season_id")})
                    if mid not in selected_ids or by_match.get(mid) != semantic:
                        raise HistoryEvidenceError("evidence_conflict")
                    found.add(mid)
                    verified.append({"document_id": str(doc.get("_id")), "digest": evidence_digest(doc)})
                if found != set(selected_ids):
                    raise HistoryEvidenceError("history_changed")
            # The fingerprint covers losing candidates and remaining heads, not just ten winners.
            return {"samples": samples[:10], "fingerprint": evidence_digest({
                "documents": sorted(observed, key=lambda row: row["key"], reverse=True),
                "boundaries": boundaries, "selected_copies": verified}),
                    "window_start": start, "window_end": end}
        finally:
            await self._close(cursors)

    async def read_recent_wins(self, global_id, scope, anchor):
        try:
            gid = numeric_id(global_id)
            if gid is None:
                raise HistoryEvidenceError("identity_unverified")
            start, end = history_window(scope, anchor)
            return await asyncio.wait_for(self._owned_double(
                lambda: self._recent_observation(gid, scope, start, end),
                changed_reason="history_changed"), timeout=self.deadline_seconds)
        except asyncio.CancelledError:
            raise
        except asyncio.TimeoutError:
            return {"status": "unknown", "reason": "local_history_timeout"}
        except HistoryEvidenceError as exc:
            return {"status": "unknown", "reason": str(exc)}
        except Exception:
            return {"status": "unknown", "reason": "local_history_read_failed"}
