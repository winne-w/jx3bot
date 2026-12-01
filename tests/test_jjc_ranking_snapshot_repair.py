"""Frozen repair construction and exact-CAS behavior, including real Mongo types.

Scripted collections below test outcome handling, not the Mongo expression
language. Type/race semantics run only on an explicitly allowed isolated Mongo.
"""
import asyncio
from copy import deepcopy
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from bson import BSON, Int64, ObjectId
from pymongo.errors import AutoReconnect

from src.domain.jjc_personal_history import personal_binding_revision
from src.services.jx3.jjc_ranking_equipment import aggregate_equipment_view
from src.services.jx3.jjc_ranking_snapshot_repair import (
    SnapshotRepairError, build_repaired_snapshot, compare_and_swap_snapshot,
    decode_snapshot_backup, exact_snapshot_guard, rollback_snapshot, snapshot_digest,
    _summary_statistics,
)
from src.utils.jjc_equipment_schema import ranking_member_revision
from tests.test_jjc_ranking_personal_history import make_personal_member, raw_row
from tests.test_jjc_ranking_history_repo import SCOPE, ANCHOR, GID

NOW = 31000


def unknown(rank=1):
    return {"rank": rank, "name": "旧名" if rank == 1 else "合成角色%d" % rank,
        "server": "旧服", "zone": "电信区", "score": 2500,
        "game_role_id": str(100 + rank), "role_id": str(100 + rank),
        "global_id": GID if rank == 1 else str(100000000000001 + rank),
        "found": False, "kungfu": None, "kungfu_id": None, "lane": "unknown",
        "kungfu_freshness": "unknown", "local_win_packet": None,
        "equipment_status": "binding_invalid", "classification_metadata_version": 1}


def known(rank):
    row = unknown(rank)
    row.update(found=True, kungfu="灵素", kungfu_id=10626, lane="healer",
               kungfu_freshness="fresh", kungfu_source="fixture_cache")
    return row


def local_member(row=None):
    row = unknown() if row is None else deepcopy(row)
    row.update(found=True, kungfu="灵素", kungfu_id=10626, lane="healer",
        kungfu_freshness="local_history", kungfu_source="local_match_history",
        kungfu_selected_source="local_match_history", kungfu_acquisition="local",
        kungfu_verified_at=None, kungfu_publish_version=None, kungfu_unknown_reason=None,
        ranking_identity_evidence={"global_id": row["global_id"], "scope": deepcopy(SCOPE),
            "anchor": ANCHOR, "read_only": True, "classification_only": True,
            "source_locator": {"server": row["server"], "name": row["name"],
                "zone": row["zone"], "role_id": row["game_role_id"]},
            "match_ids": [20], "observed_from": NOW-2, "observed_to": NOW-1,
            "validated_at": NOW-1, "input_fingerprint": "b" * 64},
        kungfu_history_evidence={"algorithm": "recent_wins_v2", "algorithm_version": 2,
            "scope": deepcopy(SCOPE), "global_id": row["global_id"],
            "window_start": SCOPE["season_start"], "window_end": ANCHOR,
            "match_ids": [20, 19, 18], "sample_count": 3, "winning_count": 3,
            "partial_roster_count": 0, "partial_roster_match_ids": [],
            "observed_at": ANCHOR-1, "observed_from": NOW-2, "observed_to": NOW-1,
            "evaluated_at": NOW, "fingerprint": "a" * 64})
    return row


def original(total=2, unknown_count=1):
    rows = [unknown(rank) if rank <= unknown_count else known(rank) for rank in range(1, total+1)]
    view = aggregate_equipment_view(timestamp=ANCHOR, scope=deepcopy(SCOPE), members=rows,
        checked_at=25000, completed_at=25001, member_revision=ranking_member_revision(SCOPE, rows),
        policy_revision="preserved-equipment-policy")
    return {"_id": ObjectId(), "timestamp": ANCHOR, "schema_version": 2,
        "ranking_display_kind": "current", "generated_at": 25001,
        "ranking_cache_time": ANCHOR, "default_week": 48, "current_season": SCOPE["season_id"],
        "week_info": "合成快照", "equipment_source": "local_win_v2", "equipment_complete": True,
        "kungfu_cache_scope": deepcopy(SCOPE), "equipment_view": view,
        "equipment_view_revision": view["equipment_view_revision"], "member_revision": view["member_revision"],
        "kungfu_statistics": _summary_statistics(view)}


def repaired(baseline=None):
    baseline = original() if baseline is None else baseline
    return build_repaired_snapshot(baseline, [local_member(baseline["equipment_view"]["members"][0])],
        expected_unknown_ranks=[1], completed_at=NOW, now=NOW)


class BuilderTests(unittest.TestCase):
    def test_personal_missing_original_id_repairs_without_borrowing_profile_locator(self):
        from tests.test_jjc_ranking_personal_accountless import accountless_member, accountless_row
        from src.domain.jjc_personal_history import ranking_personal_provenance
        source = unknown(); source["game_role_id"] = ""
        with patch(__name__ + ".unknown", return_value=source):
            baseline = original(total=1)
        raw = accountless_row(); raw["personInfo"]["gameRoleId"] = ""
        replacement = accountless_member(); replacement["game_role_id"] = None
        proof = replacement["ranking_personal_history_evidence"]
        proof["source_member"]["game_role_id"] = None
        proof["provenance"] = ranking_personal_provenance(raw, baseline["default_week"])
        repaired = build_repaired_snapshot(baseline, [replacement], expected_unknown_ranks=[1],
            completed_at=NOW, now=NOW, source_rows={1: raw}, source_cache_time=ANCHOR)
        row = repaired["equipment_view"]["members"][0]
        self.assertTrue(row["found"])
        self.assertIsNone(row["game_role_id"])
        self.assertNotIn("role_id", row)
        self.assertNotIn("global_id", row)

    def test_missing_original_id_does_not_authorize_normal_numeric_proof(self):
        source = unknown(); source["game_role_id"] = None
        with patch(__name__ + ".unknown", return_value=source):
            baseline = original(total=1)
        changed = local_member(source)
        self.assert_code("local_locator_missing", lambda: build_repaired_snapshot(
            baseline, [changed], expected_unknown_ranks=[1], completed_at=NOW, now=NOW))

    def assert_code(self, code, call):
        with self.assertRaises(SnapshotRepairError) as cm:
            call()
        self.assertEqual(cm.exception.code, code)

    def test_preserves_all_976_rows_and_original_policy_window_headers(self):
        baseline = original(total=1000, unknown_count=24)
        before = BSON.encode(baseline)
        changes = [local_member(row) for row in baseline["equipment_view"]["members"][:24]]
        result = build_repaired_snapshot(baseline, changes, expected_unknown_ranks=list(range(1,25)),
            completed_at=NOW, now=NOW)
        self.assertEqual(BSON.encode(baseline), before)
        for old, new in zip(baseline["equipment_view"]["members"][24:], result["equipment_view"]["members"][24:]):
            self.assertEqual(BSON.encode(old), BSON.encode(new))
        for key in baseline:
            if key not in ("equipment_view", "equipment_view_revision", "member_revision", "kungfu_statistics"):
                self.assertEqual(BSON.encode({"v": result[key]}), BSON.encode({"v": baseline[key]}))
        self.assertEqual(result["equipment_view"]["checked_at"], 25000)
        self.assertEqual(result["equipment_view"]["completed_at"], NOW)
        self.assertEqual(result["equipment_view"]["equipment_policy_revision"], "preserved-equipment-policy")
        self.assertNotEqual(result["member_revision"], baseline["member_revision"])
        for ceiling in (50,100,200,1000):
            stats = result["kungfu_statistics"]["top_%d" % ceiling]
            self.assertEqual(stats["total_valid_count"], ceiling)
            self.assertEqual(stats["invalid_count"], 0)
            self.assertEqual(stats["kungfu_cache"]["local_history"], 24)
            self.assertEqual(stats["kungfu_cache"]["classification_coverage"], 1)

    def test_no_repository_or_equipment_reselection_calls(self):
        baseline = original()
        with patch("src.services.jx3.jjc_ranking_equipment_view.JjcRankingEquipmentViewService.build_frozen_view", side_effect=AssertionError("write/reselect tripwire")), patch("src.services.jx3.jjc_ranking.JjcRankingService.save_ranking_stats", side_effect=AssertionError("write tripwire")):
            self.assertTrue(repaired(baseline)["equipment_view"]["members"][0]["found"])

    def test_unknown_whitelist_exact_and_duplicate_ranks_rejected(self):
        baseline = original()
        self.assert_code("unknown_set_changed", lambda: build_repaired_snapshot(baseline, [local_member()],
            expected_unknown_ranks=[2], completed_at=NOW, now=NOW))
        self.assert_code("invalid_unknown_ranks", lambda: build_repaired_snapshot(baseline, [local_member()],
            expected_unknown_ranks=[1,1], completed_at=NOW, now=NOW))
        self.assert_code("replacement_set_conflict", lambda: build_repaired_snapshot(baseline, [local_member(),local_member()],
            expected_unknown_ranks=[1], completed_at=NOW, now=NOW))

    def test_changed_frozen_tuple_cannot_enter_repair(self):
        for key,value in (("name","其他人"),("score",2501),("zone","其他区"),("game_role_id","999")):
            row=local_member();row[key]=value
            self.assert_code("source_member_conflict", lambda: build_repaired_snapshot(original(),[row],
                expected_unknown_ranks=[1],completed_at=NOW,now=NOW))

    def test_wrong_scope_anchor_gid_and_authority_rejected(self):
        for key,value,code in (("window_end",ANCHOR+1,"replacement_window_conflict"),
                               ("window_start",1001,"replacement_window_conflict")):
            row=local_member();row["kungfu_history_evidence"][key]=value
            self.assert_code(code,lambda: build_repaired_snapshot(original(),[row],expected_unknown_ranks=[1],completed_at=NOW,now=NOW))
        row=local_member();row["global_id"]="999"
        self.assert_code("local_global_id_conflict",lambda: build_repaired_snapshot(original(),[row],expected_unknown_ranks=[1],completed_at=NOW,now=NOW))
        row=local_member();row["display_identity_id"]="not-authorized"
        self.assert_code("replacement_authority_forbidden",lambda: build_repaired_snapshot(original(),[row],expected_unknown_ranks=[1],completed_at=NOW,now=NOW))
        row=local_member();row["ranking_identity_evidence"]["canonical_identity_id"]="not-authorized"
        self.assert_code("invalid_local_proof",lambda: build_repaired_snapshot(original(),[row],expected_unknown_ranks=[1],completed_at=NOW,now=NOW))

    def test_future_completion_and_future_packet_are_rejected(self):
        self.assert_code("invalid_completion_time",lambda: build_repaired_snapshot(original(),[local_member()],expected_unknown_ranks=[1],completed_at=NOW+1,now=NOW))
        row=local_member();row["local_win_packet"]={"match_time":ANCHOR+1}
        self.assert_code("replacement_window_conflict",lambda: build_repaired_snapshot(original(),[row],expected_unknown_ranks=[1],completed_at=NOW,now=NOW))

    def test_personal_member_requires_original_row_and_source_anchor(self):
        baseline=original();row=make_personal_member()
        self.assert_code("personal_source_required",lambda: build_repaired_snapshot(baseline,[row],expected_unknown_ranks=[1],completed_at=NOW,now=NOW))
        self.assert_code("source_anchor_conflict",lambda: build_repaired_snapshot(baseline,[row],expected_unknown_ranks=[1],completed_at=NOW,source_rows={1:raw_row()},source_cache_time=ANCHOR+1,now=NOW))
        result=build_repaired_snapshot(baseline,[row],expected_unknown_ranks=[1],completed_at=NOW,source_rows={1:raw_row()},source_cache_time=ANCHOR,now=NOW)
        selected=result["equipment_view"]["members"][0]
        self.assertEqual(selected["binding_revision"],personal_binding_revision(selected,SCOPE))
        self.assertEqual(result["kungfu_statistics"]["top_1000"]["kungfu_cache"]["personal_history"],1)
        bad=raw_row();bad["score"]+=1
        self.assert_code("source_row_conflict",lambda: build_repaired_snapshot(baseline,[row],expected_unknown_ranks=[1],completed_at=NOW,source_rows={1:bad},source_cache_time=ANCHOR,now=NOW))

    def test_future_observation_and_raw_numeric_identity_cannot_be_smuggled(self):
        row=local_member();row["kungfu_history_evidence"]["evaluated_at"]=NOW+1
        self.assert_code("invalid_evidence_observation",lambda: build_repaired_snapshot(original(),[row],expected_unknown_ranks=[1],completed_at=NOW,now=NOW))
        row=local_member();row["ranking_identity_evidence"]["validated_at"]=NOW+1
        self.assert_code("invalid_identity_observation",lambda: build_repaired_snapshot(original(),[row],expected_unknown_ranks=[1],completed_at=NOW,now=NOW))
        row=make_personal_member();raw=raw_row();raw["personInfo"]["globalId"]=GID
        self.assert_code("personal_source_has_numeric_identity",lambda: build_repaired_snapshot(original(),[row],expected_unknown_ranks=[1],completed_at=NOW,source_rows={1:raw},source_cache_time=ANCHOR,now=NOW))

    def test_backup_digest_and_snapshot_schema_are_both_verified(self):
        baseline=original();encoded=BSON.encode(baseline)
        self.assertEqual(BSON.encode(decode_snapshot_backup(encoded,expected_sha256=snapshot_digest(baseline))),encoded)
        self.assert_code("backup_digest_mismatch",lambda: decode_snapshot_backup(encoded,expected_sha256="0"*64))


class ScriptedCollection:
    name="jjc_ranking_stat_summaries"
    def __init__(self, doc, fault=None):
        self.document=deepcopy(doc);self.fault=fault;self.writes=0;self.reads=0
    async def find_one(self, query, **kwargs):
        self.reads+=1
        if self.fault=="readback" and self.reads>1:raise AutoReconnect("synthetic")
        return deepcopy(self.document)
    async def replace_one(self, query, replacement, upsert=False):
        self.writes+=1
        assert upsert is False
        if self.fault=="before":raise AutoReconnect("synthetic")
        if self.fault=="cancel":raise asyncio.CancelledError()
        literal={item["k"]:item["v"] for item in query["$expr"]["$and"][0]["$eq"][1]["$literal"]}
        if self.fault=="race":self.document["week_info"]="newer metadata"
        if BSON.encode(self.document)!=BSON.encode(literal):return SimpleNamespace(acknowledged=True,matched_count=0)
        self.document=deepcopy(replacement)
        if self.fault=="after":raise AutoReconnect("synthetic")
        return SimpleNamespace(acknowledged=self.fault!="unack",matched_count=1)


class OutcomeTests(unittest.IsolatedAsyncioTestCase):
    async def assert_code(self,code,awaitable):
        with self.assertRaises(SnapshotRepairError) as cm:await awaitable
        self.assertEqual(cm.exception.code,code)

    async def test_apply_then_exact_idempotency_and_cas_rollback(self):
        old=original();new=repaired(old);col=ScriptedCollection(old)
        self.assertEqual((await compare_and_swap_snapshot(col,old,new))["status"],"published")
        self.assertEqual((await compare_and_swap_snapshot(col,old,new))["status"],"already_applied")
        self.assertEqual(col.writes,1)
        self.assertEqual((await rollback_snapshot(col,applied=new,backup=old))["status"],"published")
        self.assertEqual(BSON.encode(col.document),BSON.encode(old))

    async def test_lost_ack_resolves_only_exact_candidate_without_write_replay(self):
        for fault in ("after","unack"):
            old=original();new=repaired(old);col=ScriptedCollection(old,fault)
            result=await compare_and_swap_snapshot(col,old,new)
            self.assertTrue(result["recovered"]);self.assertEqual(col.writes,1)
        for fault in ("before","readback"):
            old=original();new=repaired(old);col=ScriptedCollection(old,fault)
            await self.assert_code("publish_unknown",compare_and_swap_snapshot(col,old,new))
            self.assertEqual(col.writes,1)

    async def test_metadata_race_and_later_rollback_are_not_overwritten(self):
        old=original();new=repaired(old);col=ScriptedCollection(old,"race")
        await self.assert_code("conflict",compare_and_swap_snapshot(col,old,new))
        self.assertEqual(col.document["week_info"],"newer metadata")
        col=ScriptedCollection(new);col.document["week_info"]="later writer"
        await self.assert_code("conflict",rollback_snapshot(col,applied=new,backup=old))
        self.assertEqual(col.writes,0)

    async def test_wrong_headers_and_oversized_command_reject_before_io(self):
        old=original();new=repaired(old);col=ScriptedCollection(old)
        new["ranking_cache_time"]+=.1
        await self.assert_code("immutable_header_changed",compare_and_swap_snapshot(col,old,new))
        new=repaired(old)
        await self.assert_code("repair_command_too_large",compare_and_swap_snapshot(col,old,new,max_command_bytes=1024))
        self.assertEqual((col.reads,col.writes),(0,0))

    async def test_cancellation_propagates_and_is_not_replayed(self):
        old=original();new=repaired(old);col=ScriptedCollection(old,"cancel")
        with self.assertRaises(asyncio.CancelledError):await compare_and_swap_snapshot(col,old,new)
        self.assertEqual(col.writes,1)


@unittest.skipUnless(os.environ.get("JJC_TEST_MONGO_URI"),"explicit isolated Mongo URI required")
class MongoTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from motor.motor_asyncio import AsyncIOMotorClient
        from tests.test_jjc_kungfu_refresh_mongo import checked_test_uri
        uri=checked_test_uri(os.environ["JJC_TEST_MONGO_URI"])
        self.client=AsyncIOMotorClient(uri,serverSelectionTimeoutMS=2000,socketTimeoutMS=5000)
        self.database_name="jjc_snapshot_repair_test_"+uuid4().hex
        self.database=self.client[self.database_name];self.col=self.database.jjc_ranking_stat_summaries
        self.addAsyncCleanup(self.cleanup_owned_database)
    async def cleanup_owned_database(self):
        try:
            self.assertTrue(self.database_name.startswith("jjc_snapshot_repair_test_") and len(self.database_name)==len("jjc_snapshot_repair_test_")+32)
            await self.client.drop_database(self.database_name)
        finally:self.client.close()

    async def test_real_numeric_types_nested_arrays_missing_and_metadata_drift(self):
        baseline=original()
        baseline["numeric_shapes"]={"literal":"$not_a_field","dot.key":[1,Int64(2),3.0],"nullable":None}
        await self.col.insert_one(deepcopy(baseline));guard=exact_snapshot_guard(baseline)
        self.assertIsNotNone(await self.col.find_one(guard))
        for change in (
            lambda d:d["numeric_shapes"].update({"dot.key":[1.0,Int64(2),3.0]}),
            lambda d:d["numeric_shapes"].update({"dot.key":[1,2,3.0]}),
            lambda d:d["numeric_shapes"].pop("nullable"),
            lambda d:d.update(generated_at=float(d["generated_at"])),
            lambda d:d.update(week_info="different"),
        ):
            changed=deepcopy(baseline);change(changed)
            await self.col.replace_one({"_id":baseline["_id"]},changed)
            self.assertIsNone(await self.col.find_one(guard))
        await self.col.replace_one({"_id":baseline["_id"]},deepcopy(baseline))
        result=await compare_and_swap_snapshot(self.col,baseline,repaired(baseline))
        self.assertEqual(result["status"],"published")

    async def test_real_1000_member_literal_and_type_tree_are_executable(self):
        baseline=original(total=1000,unknown_count=24)
        rows=[local_member(row) for row in baseline["equipment_view"]["members"][:24]]
        new=build_repaired_snapshot(baseline,rows,expected_unknown_ranks=list(range(1,25)),completed_at=NOW,now=NOW)
        await self.col.insert_one(deepcopy(baseline))
        self.assertEqual((await compare_and_swap_snapshot(self.col,baseline,new))["status"],"published")
        self.assertEqual((await compare_and_swap_snapshot(self.col,baseline,new))["status"],"already_applied")

    async def test_real_concurrent_writers_only_one_candidate_wins_and_rollback_fences(self):
        baseline=original();await self.col.insert_one(deepcopy(baseline));a=repaired(baseline)
        b=deepcopy(a);b["repair_note"]="another explicit candidate"
        results=await asyncio.gather(compare_and_swap_snapshot(self.col,baseline,a),compare_and_swap_snapshot(self.col,baseline,b),return_exceptions=True)
        self.assertEqual(sum(isinstance(x,dict) and x["status"]=="published" for x in results),1)
        winner=await self.col.find_one({"_id":baseline["_id"]})
        loser=b if BSON.encode(winner)==BSON.encode(a) else a
        with self.assertRaises(SnapshotRepairError):await rollback_snapshot(self.col,applied=loser,backup=baseline)
        await rollback_snapshot(self.col,applied=winner,backup=baseline)
        self.assertEqual(BSON.encode(await self.col.find_one({"_id":baseline["_id"]})),BSON.encode(baseline))


if __name__=="__main__":unittest.main()

