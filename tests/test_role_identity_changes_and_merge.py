from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock

from bson import ObjectId

from scripts.merge_transferred_role_identities import apply_merges, plan_merges
from src.storage.mongo_repos.role_identity_changes_repo import (
    RoleIdentityChangesRepo,
    classify_identity_change,
    normalize_identity_snapshot,
)


class _FakeAsyncCollection:
    def __init__(self):
        self.docs = []

    async def update_one(self, filt, update, upsert=False):
        for doc in self.docs:
            if all(self._match_field(doc, k, v) for k, v in filt.items()):
                return
        if upsert and "$setOnInsert" in update:
            self.docs.append(dict(update["$setOnInsert"]))

    @staticmethod
    def _match_field(doc, key, val):
        cur = doc
        for part in key.split("."):
            if not isinstance(cur, dict):
                return False
            cur = cur.get(part)
        return cur == val

    def find(self, filt, projection=None):
        matched = [
            dict(d) for d in self.docs
            if all(self._match_field(d, k, v) for k, v in filt.items())
        ]

        class _Cursor:
            def __init__(self, rows):
                self._rows = rows

            def sort(self, field, direction):
                self._rows.sort(key=lambda r: r.get(field) or 0, reverse=(direction < 0))
                return self

            def limit(self, n):
                self._rows = self._rows[:n]
                return self

            async def to_list(self, length=None):
                return self._rows[:length] if length is not None else list(self._rows)

        return _Cursor(matched)


class TokenEvents(unittest.IsolatedAsyncioTestCase):
    async def test_distinct_rotations_same_match(self):
        col = _FakeAsyncCollection()
        repo = RoleIdentityChangesRepo({"role_identity_changes": col})
        for old, new in [("a", "b"), ("a", "b"), ("b", "c")]:
            await repo.record_change(global_id="100", before={"global_role_id": old},
                                     after={"global_role_id": new}, evidence_match_id=3,
                                     evidence_source="sk01_recovery")
        self.assertEqual([d["change_type"] for d in col.docs], ["token_rotated"] * 2)


class _FakeSyncCollection:
    def __init__(self, initial=None):
        self.docs = list(initial or [])

    def find(self, filt=None, projection=None):
        filt = filt or {}
        if "_id" in filt and isinstance(filt["_id"], dict) and "$in" in filt["_id"]:
            ids = set(filt["_id"]["$in"])
            return [dict(d) for d in self.docs if d.get("_id") in ids]
        return [dict(d) for d in self.docs]

    def find_one(self, filt=None, projection=None, sort=None):
        filt = filt or {}
        matched = []
        for d in self.docs:
            ok = True
            for k, v in filt.items():
                if k == "equipment_winner_gids_v1":
                    if v not in (d.get("equipment_winner_gids_v1") or []):
                        ok = False
                else:
                    if d.get(k) != v:
                        ok = False
            if ok:
                matched.append(dict(d))
        if sort:
            field, direction = sort[0]
            matched.sort(key=lambda r: r.get(field) or 0, reverse=(direction < 0))
        return matched[0] if matched else None

    def aggregate(self, pipeline, allowDiskUse=False):
        by_sk = {}
        for d in self.docs:
            sk = d.get("global_role_id")
            if isinstance(sk, str) and sk:
                by_sk.setdefault(sk, []).append(d["_id"])
        return [
            {"_id": sk, "count": len(ids), "ids": ids}
            for sk, ids in by_sk.items()
            if len(ids) > 1
        ]

    def delete_many(self, filt):
        ids = set(filt["_id"]["$in"])
        before = len(self.docs)
        self.docs = [d for d in self.docs if d.get("_id") not in ids]
        res = MagicMock()
        res.deleted_count = before - len(self.docs)
        return res

    def update_one(self, filt, update, upsert=False):
        for d in self.docs:
            if all(d.get(k) == v for k, v in filt.items()):
                if "$set" in update:
                    d.update(update["$set"])
                return
        if upsert and "$setOnInsert" in update:
            self.docs.append(dict(update["$setOnInsert"]))


class TestRoleIdentityChangesRepo(unittest.IsolatedAsyncioTestCase):
    async def test_classify_and_record_idempotent(self):
        col = _FakeAsyncCollection()
        fake_db = {"role_identity_changes": col}
        repo = RoleIdentityChangesRepo(db=fake_db)

        before = {"zone": "电信区", "server": "梦江南", "name": "拾霜", "role_id": "35182467", "global_role_id": "SK01-A"}
        after = {"zone": "电信区", "server": "蝶恋花", "name": "拾霜", "role_id": "36390615", "global_role_id": "SK01-A"}

        self.assertEqual(
            classify_identity_change(normalize_identity_snapshot(before), normalize_identity_snapshot(after)),
            "transfer",
        )
        await repo.record_change(
            global_id="216172782150098875",
            before=before,
            after=after,
            evidence_source="match_replay",
            evidence_match_id=276771736,
            observed_at=1796551067,
        )
        # Idempotent second write with same match_id should not duplicate
        await repo.record_change(
            global_id="216172782150098875",
            before=before,
            after=after,
            evidence_source="match_replay",
            evidence_match_id=276771736,
            observed_at=1796551067,
        )
        self.assertEqual(len(col.docs), 1)
        rows = await repo.list_by_global_id("216172782150098875")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["change_type"], "transfer")
        gids = await repo.find_global_ids_by_previous_identity(server="梦江南", name="拾霜")
        self.assertEqual(gids, ["216172782150098875"])


class TestMergeTransferredRoleIdentities(unittest.TestCase):
    def test_plan_and_apply_merges_primary_and_records_change(self):
        primary_id = ObjectId()
        orphan_id = ObjectId()
        fake_db = MagicMock()
        fake_db.role_identities = _FakeSyncCollection([
            {
                "_id": primary_id,
                "zone": "电信区",
                "server": "梦江南",
                "name": "拾霜",
                "role_id": "35182467",
                "game_role_id": "35182467",
                "global_role_id": "SK01-SHISHUANG",
                "global_id": "216172782150098875",
            },
            {
                "_id": orphan_id,
                "zone": "电信区",
                "server": "蝶恋花",
                "name": "拾霜",
                "role_id": "36390615",
                "game_role_id": "36390615",
                "global_role_id": "SK01-SHISHUANG",
            },
        ])
        fake_db.jjc_match_detail = _FakeSyncCollection([
            {
                "match_id": 276771736,
                "equipment_read_time_v1": 1796551067,
                "equipment_winner_gids_v1": ["216172782150098875"],
                "data": {
                    "detail": {
                        "team1": {
                            "players_info": [
                                {
                                    "global_id": "216172782150098875",
                                    "server": "蝶恋花",
                                    "role_name": "拾霜·蝶恋花",
                                    "role_id": "36390615",
                                    "zone": "电信区",
                                }
                            ]
                        },
                        "team2": {"players_info": []},
                    }
                },
            }
        ])
        fake_db.jjc_kungfu_refresh_queue = _FakeSyncCollection([{"_id": orphan_id}])
        fake_db.role_identity_changes = _FakeSyncCollection([])

        mergeable, skipped = plan_merges(fake_db)
        self.assertEqual(len(mergeable), 1)
        self.assertEqual(len(skipped), 0)
        self.assertEqual(mergeable[0]["mode"], "migrate_primary_to_orphan")

        with tempfile.TemporaryDirectory() as tmpdir:
            backup_path = os.path.join(tmpdir, "backup.json")
            summary = apply_merges(fake_db, mergeable, backup_path)
            self.assertEqual(summary, {"migrated": 1, "orphans_deleted": 1, "changes_recorded": 1})
            self.assertTrue(os.path.exists(backup_path))
            with open(backup_path, "r", encoding="utf-8") as fh:
                backup = json.load(fh)
            self.assertEqual(len(backup["role_identities"]), 2)

        self.assertEqual(len(fake_db.role_identities.docs), 1)
        merged = fake_db.role_identities.docs[0]
        self.assertEqual(merged["_id"], primary_id)
        self.assertEqual(merged["global_id"], "216172782150098875")
        self.assertEqual(merged["server"], "蝶恋花")
        self.assertEqual(merged["role_id"], "36390615")
        self.assertEqual(len(fake_db.jjc_kungfu_refresh_queue.docs), 0)
        self.assertEqual(len(fake_db.role_identity_changes.docs), 1)
        self.assertEqual(fake_db.role_identity_changes.docs[0]["change_type"], "transfer")


if __name__ == "__main__":
    unittest.main()
