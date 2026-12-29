from __future__ import annotations

from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Optional

from src.infra.mongo import get_db

_SNAPSHOT_FIELDS = ("zone", "server", "name", "role_id", "game_role_id", "global_role_id")


def _clean_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def normalize_identity_snapshot(doc: Optional[Dict[str, Any]]) -> Dict[str, Optional[str]]:
    source = doc if isinstance(doc, dict) else {}
    snap = {field: _clean_text(source.get(field)) for field in _SNAPSHOT_FIELDS}
    if not snap["role_id"] and snap["game_role_id"]:
        snap["role_id"] = snap["game_role_id"]
    if not snap["game_role_id"] and snap["role_id"]:
        snap["game_role_id"] = snap["role_id"]
    return snap


def classify_identity_change(
    before: Dict[str, Optional[str]],
    after: Dict[str, Optional[str]],
) -> Optional[str]:
    server_changed = bool(before.get("server") and after.get("server") and before["server"] != after["server"])
    role_id_changed = bool(before.get("role_id") and after.get("role_id") and before["role_id"] != after["role_id"])
    name_changed = bool(before.get("name") and after.get("name") and before["name"] != after["name"])
    token_changed = bool(
        before.get("global_role_id")
        and after.get("global_role_id")
        and before["global_role_id"] != after["global_role_id"]
    )
    transferred = server_changed or role_id_changed
    if transferred and name_changed:
        return "transfer_and_rename"
    if transferred:
        return "transfer"
    if name_changed:
        return "rename"
    if token_changed:
        return "token_rotated"
    return None


class RoleIdentityChangesRepo:
    COLLECTION = "role_identity_changes"

    def __init__(self, db: Any = None) -> None:
        self._db = db

    def _col(self):
        database = self._db if self._db is not None else get_db()
        return database[self.COLLECTION]

    async def has_previous_token(self, global_id: str, token: str) -> bool:
        return bool(await self._col().find_one(
            {"global_id": global_id, "before.global_role_id": token}, {"_id": 1}))

    async def record_change(
        self,
        *,
        global_id: Any,
        before: Dict[str, Any],
        after: Dict[str, Any],
        evidence_source: str,
        evidence_match_id: Optional[int] = None,
        observed_at: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        gid = _clean_text(global_id)
        if not gid:
            return None
        before_snap = normalize_identity_snapshot(before)
        after_snap = normalize_identity_snapshot(after)
        change_type = classify_identity_change(before_snap, after_snap)
        if change_type is None:
            return None

        ts = float(observed_at) if observed_at is not None else time.time()
        doc: Dict[str, Any] = {
            "global_id": gid,
            "change_type": change_type,
            "before": before_snap,
            "after": after_snap,
            "evidence_source": str(evidence_source or "unknown"),
            "evidence_match_id": int(evidence_match_id) if evidence_match_id is not None else None,
            "observed_at": ts,
            "created_at": datetime.now(timezone.utc),
        }

        if doc["evidence_match_id"] is not None:
            filt: Dict[str, Any] = {
                "global_id": gid,
                "change_type": change_type,
                "evidence_match_id": doc["evidence_match_id"],
            }
        else:
            filt = {
                "global_id": gid,
                "change_type": change_type,
                "before.server": before_snap["server"],
                "before.name": before_snap["name"],
                "before.role_id": before_snap["role_id"],
                "after.server": after_snap["server"],
                "after.name": after_snap["name"],
                "after.role_id": after_snap["role_id"],
            }

        if change_type == "token_rotated":
            filt.update({"before.global_role_id": before_snap["global_role_id"],
                         "after.global_role_id": after_snap["global_role_id"]})
        await self._col().update_one(filt, {"$setOnInsert": doc}, upsert=True)
        return doc

    async def list_by_global_id(self, global_id: Any, *, limit: int = 50) -> List[Dict[str, Any]]:
        gid = _clean_text(global_id)
        if not gid:
            return []
        cursor = self._col().find({"global_id": gid}).sort("observed_at", -1).limit(max(1, int(limit)))
        return await cursor.to_list(length=max(1, int(limit)))

    async def find_global_ids_by_previous_identity(self, *, server: str, name: str) -> List[str]:
        srv = _clean_text(server)
        nm = _clean_text(name)
        if not srv or not nm:
            return []
        cursor = self._col().find(
            {"before.server": srv, "before.name": nm},
            {"global_id": 1},
        )
        rows = await cursor.to_list(length=50)
        seen: List[str] = []
        for row in rows:
            gid = _clean_text(row.get("global_id"))
            if gid and gid not in seen:
                seen.append(gid)
        return seen
