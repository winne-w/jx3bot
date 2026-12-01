"""Exact-match, self-only raw evidence reads. No identities or projections write."""
import asyncio
from copy import deepcopy
from bson import BSON

from src.domain.jjc_personal_history import digest, positive, finite_time, validate_provenance, valid_scope
from src.domain.kungfu_catalog import KUNGFU_BY_ID
from src.domain.snapshots import build_equipment_snapshot
from src.infra.mongo import get_db
from src.storage.mongo_repos.jjc_ranking_history_repo import (
    PROJECTION, match_parts, inspect_detail_rosters, validate_replay_consistency,
    connect_replay_player, player_global_id,
)


PERSONAL_PROJECTION = {**PROJECTION, "_id": 0, "data.match_id": 1, "data.match_time": 1,
    "data.season_id": 1, "data.detail.season_id": 1, "data.detail.basic_info.start_time": 1}
# Every declaration inspected below must survive the real Mongo projection.
for _prefix in ("data", "data.detail", "data.detail.basic_info", "data.replay.data"):
    for _field in ("pvp_type", "match_type", "type"):
        PERSONAL_PROJECTION[_prefix + "." + _field] = 1
for _prefix in ("data", "data.detail", "data.detail.basic_info"):
    for _field in ("match_time", "start_time"):
        PERSONAL_PROJECTION[_prefix + "." + _field] = 1
PERSONAL_PROJECTION["data.replay.data.season_id"] = 1
for _side in ("team1", "team2"):
    for _field in ("person_id", "mmr", "equipment_snapshot_hash"):
        PERSONAL_PROJECTION["data.detail." + _side + ".players_info." + _field] = 1
_REASONS = frozenset(("personal_weapon_invalid_history", "personal_weapon_account_missing",
    "personal_weapon_match_missing",
    "personal_weapon_match_ambiguous", "personal_weapon_mode_conflict", "personal_weapon_match_conflict",
    "personal_weapon_season_conflict", "personal_weapon_time_conflict", "personal_weapon_winner_conflict",
    "personal_weapon_target_missing", "personal_weapon_target_ambiguous", "personal_weapon_kungfu_conflict",
    "personal_weapon_snapshot_missing", "personal_weapon_snapshot_conflict", "personal_weapon_read_limit"))


def _unknown_packet(latest, reason):
    return {"source": "personal_history_v1", "match_id": latest["match_id"],
        "match_time": latest["match_time"], "self_kungfu_id": latest["kungfu_id"],
        "self_icon_id": latest["kungfu_id"], "team_ready": False, "teammates": [],
        "equipment_state": "unknown", "weapon_name": None, "weapon_quality": None,
        "weapon_icon": None, "missing_reasons": {"weapon": reason}}


class JjcRankingPersonalHistoryRepo:
    def __init__(self, db=None):
        self.db = db

    async def _read(self, collection, query, projection):
        cursor = collection.find(query, projection).limit(2).max_time_ms(1500).batch_size(2)
        try:
            rows, size = [], 0
            async for row in cursor:
                size += len(BSON.encode(row))
                if size > 512 * 1024:
                    raise ValueError("personal_weapon_read_limit")
                rows.append(deepcopy(row))
            return rows
        finally:
            await cursor.close()

    async def read_self_weapon(self, provenance, latest_win, scope, anchor):
        """One observation; service compares two including raw target/snapshot.

        Account equality alone never locates a role. All target tuple fields
        are required and exactly one same-match row must satisfy the conjunction.
        A missing latest target never causes a search for an older winning game.
        """
        observed = {"match": [], "snapshot": []}
        try:
            validate_provenance(provenance)
            latest = latest_win
            if (not valid_scope(scope) or not finite_time(anchor) or not isinstance(latest, dict)
                    or positive(latest.get("match_id")) is None or type(latest.get("match_id")) is not int
                    or not finite_time(latest.get("match_time")) or latest.get("won") is not True
                    or type(latest.get("kungfu_id")) is not int or latest["kungfu_id"] not in KUNGFU_BY_ID
                    or type(latest.get("total_mmr")) is not int or latest["total_mmr"] < 0):
                raise ValueError("personal_weapon_invalid_history")
            if provenance["person_id"] is None:
                raise ValueError("personal_weapon_account_missing")
            db = self.db if self.db is not None else get_db()
            rows = await self._read(db.jjc_match_detail, {"match_id": latest["match_id"]}, PERSONAL_PROJECTION)
            observed["match"] = rows
            if len(rows) != 1:
                raise ValueError("personal_weapon_match_missing" if not rows else "personal_weapon_match_ambiguous")
            document = rows[0]
            detail, replay = match_parts(document)
            validate_replay_consistency(detail, replay, allow_incomplete=True)
            data = document["data"]
            basic = detail.get("basic_info") or {}
            declarations = [source[k] for source in (data, detail, basic, replay)
                            for k in ("pvp_type", "match_type", "type") if source.get(k) not in (None, "")]
            if not declarations or any(positive(v) != 3 for v in declarations):
                raise ValueError("personal_weapon_mode_conflict")
            if type(document.get("match_id")) is not int or document["match_id"] != latest["match_id"]:
                raise ValueError("personal_weapon_match_conflict")
            for source in (data, detail, replay):
                if source.get("match_id") not in (None, "") and positive(source["match_id"]) != latest["match_id"]:
                    raise ValueError("personal_weapon_match_conflict")
            for source in (document, data, detail, replay):
                if source.get("season_id") not in (None, "", scope["season_id"]):
                    raise ValueError("personal_weapon_season_conflict")
            times = [source[k] for source in (data, detail, basic) for k in ("match_time", "start_time")
                     if source.get(k) not in (None, "")]
            if (not times or any(not finite_time(t) or t != latest["match_time"] for t in times)
                    or not max(scope["season_start"], anchor - 14 * 86400) <= latest["match_time"] <= anchor):
                raise ValueError("personal_weapon_time_conflict")
            rosters, _ = inspect_detail_rosters(detail)
            teams = [detail[k] for k in ("team1", "team2") if isinstance(detail.get(k), dict)]
            if (any("won" in team and type(team["won"]) is not bool for team in teams)
                    or sum(team.get("won") is True for team in teams) > 1):
                raise ValueError("personal_weapon_winner_conflict")
            spec = KUNGFU_BY_ID[latest["kungfu_id"]]
            targets = [player for _, team, player in rosters
                if player.get("person_id") == provenance["person_id"]
                and player.get("server") == latest["server"] and player.get("zone") == latest["zone"]
                and positive(player.get("kungfu_id")) == latest["kungfu_id"]
                and player.get("kungfu") in (spec.name, spec.pinyin)
                and type(player.get("mmr")) is int and player["mmr"] == latest["total_mmr"]
                and team.get("won") is True]
            if len(targets) != 1:
                raise ValueError("personal_weapon_target_missing" if not targets else "personal_weapon_target_ambiguous")
            for replay_player in replay.get("players") or []:
                connection = connect_replay_player(detail, replay_player,
                    player_global_id(replay_player, replay=True), allow_incomplete=True)
                if connection and connection[1] is targets[0]:
                    declared_kid = replay_player.get("kungfu_id")
                    if declared_kid not in (None, "") and positive(declared_kid) != latest["kungfu_id"]:
                        raise ValueError("personal_weapon_kungfu_conflict")
            snapshot_hash = targets[0].get("equipment_snapshot_hash")
            if (not isinstance(snapshot_hash, str) or len(snapshot_hash) != 64
                    or any(c not in "0123456789abcdef" for c in snapshot_hash)):
                raise ValueError("personal_weapon_snapshot_missing")
            snapshots = await self._read(db.jjc_equipment_snapshot, {"snapshot_hash": snapshot_hash},
                {"_id": 0, "snapshot_hash": 1, "armors": 1, "schema_version": 1})
            observed["snapshot"] = snapshots
            if len(snapshots) != 1 or not isinstance(snapshots[0].get("armors"), list) or not snapshots[0]["armors"]:
                raise ValueError("personal_weapon_snapshot_missing")
            snapshot = snapshots[0]
            if (any(not isinstance(item, dict) for item in snapshot["armors"])
                    or "schema_version" in snapshot and (type(snapshot["schema_version"]) is not int
                        or snapshot["schema_version"] != 1)):
                raise ValueError("personal_weapon_snapshot_conflict")
            normalized = build_equipment_snapshot(snapshot["armors"])
            if normalized["snapshot_hash"] != snapshot_hash:
                raise ValueError("personal_weapon_snapshot_conflict")
            from src.services.jx3.jjc_ranking_equipment import classify_equipment
            packet = _unknown_packet(latest, "weapon_missing")
            packet.update(classify_equipment(normalized["armors"][0]))
            return {"status": "ok", "packet": packet, "fingerprint": digest(observed)}
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Never include raw account, signature, endpoint or exception text.
            reason = str(exc) if isinstance(exc, ValueError) and str(exc) in _REASONS else "personal_weapon_read_failed"
            return {"status": "unknown", "reason": reason,
                    "packet": _unknown_packet(latest_win, reason), "fingerprint": digest(observed)}
