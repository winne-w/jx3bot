"""Read performance contracts; injected service and isolated local Mongo only."""
import asyncio
from copy import deepcopy
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from motor.motor_asyncio import AsyncIOMotorClient
from src.storage.mongo_repos.jjc_ranking_stats_repo import JjcRankingStatsRepo, EquipmentSnapshotError
from src.utils.jjc_equipment_schema import ValidatedEquipmentViewCache
from tests.test_jjc_ranking_equipment_router import EquipmentRouterAsgiTests, RouteStats
from tests.jjc_equipment_fixtures import TIMESTAMP, SCOPE, MEMBER_REVISION


class PayloadRoutes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await EquipmentRouterAsgiTests.asyncSetUp(self)
        self.loop = asyncio.get_running_loop()
        self.loop.set_debug(False)

    async def test_compact_bootstrap_matches_old_view_without_redundant_statistics(self):
        params = {"action": "read", "timestamp": TIMESTAMP, "equipment_contract": "2"}
        old = (await self.client.get("/api/jjc/ranking-stats", params=params)).json()["data"]
        lean = (await self.client.get("/api/jjc/ranking-stats", params={**params, "omit_statistics": "true"})).json()["data"]
        self.assertIn("kungfu_statistics", old)
        self.assertNotIn("kungfu_statistics", lean)
        self.assertEqual(old["equipment_view"], lean["equipment_view"])
        self.assertEqual(old["bootstrap_manifest"], lean["bootstrap_manifest"])
        # Returned public values never alias the projection memo.
        lean["equipment_view"]["members"].clear()
        again = await self.service.read_frozen_snapshot(TIMESTAMP, omit_statistics=True)
        self.assertGreater(len(again["equipment_view"]["members"]), 0)

    async def test_legacy_compact_optin_keeps_original_statistics(self):
        self.stats.summary.update(schema_version=1, equipment_source="legacy_v1", kungfu_statistics={"legacy": True})
        payload = await self.service.read_frozen_snapshot(TIMESTAMP, omit_statistics=True)
        self.assertEqual({"legacy": True}, payload["kungfu_statistics"])

    async def test_conditional_read_is_small_but_never_skips_qualification(self):
        params = {"timestamp": TIMESTAMP, "equipment_contract": "2", "expected_member_revision": MEMBER_REVISION,
                  "expected_frozen_source": "local_win_v2"}
        path = "/api/jjc/ranking-stats/equipment-view"
        first = await self.client.get(path, params=params)
        self.assertEqual(200, first.status_code)
        rev = first.json()["data"]["view"]["equipment_view_revision"]
        response = await self.client.get(path, params={**params, "expected_view_revision": rev})
        self.assertEqual(200, response.status_code)
        body = response.json()["data"]
        self.assertTrue(body["unchanged"])
        self.assertIsNone(body["view"])
        self.assertLess(len(response.content), len(first.content) / 2)
        self.stats.latest = TIMESTAMP + 1
        retired = (await self.client.get(path, params={**params, "expected_view_revision": rev})).json()["data"]
        self.assertTrue(retired["retired"])
        self.assertFalse(retired.get("unchanged", False))

    async def test_revision_validation_and_backend_failure_cannot_report_unchanged(self):
        params = {"timestamp": TIMESTAMP, "equipment_contract": "2", "expected_member_revision": MEMBER_REVISION,
                  "expected_frozen_source": "local_win_v2"}
        path = "/api/jjc/ranking-stats/equipment-view"
        for value in ("a", "g" * 64, "A" * 64, "x" * 10000):
            response = await self.client.get(path, params={**params, "expected_view_revision": value})
            self.assertEqual(400, response.status_code)
        async def failed(*args):
            raise RuntimeError("synthetic_failure")
        self.stats.load_frozen_equipment_context = failed
        response = await self.client.get(path, params={**params, "expected_view_revision": "a" * 64})
        self.assertEqual(503, response.status_code)
        self.assertNotIn("unchanged", response.text)

    async def test_projection_cache_observes_fresh_summary_and_revocations(self):
        one = await self.service.read_frozen_snapshot(TIMESTAMP, omit_statistics=True)
        self.stats.summary["generated_at"] += 1
        two = await self.service.read_frozen_snapshot(TIMESTAMP, omit_statistics=True)
        self.assertNotEqual(one["generated_at"], two["generated_at"])
        key = self.service._key(TIMESTAMP, SCOPE, MEMBER_REVISION)
        member = self.stats.view["members"][0]
        self.service._revoke(key, SCOPE, member, "binding_invalid")
        masked = await self.service.read_frozen_snapshot(TIMESTAMP, omit_statistics=True)
        self.assertNotEqual(two["equipment_view_revision"], masked["equipment_view_revision"])
        self.assertEqual("binding_invalid", masked["equipment_view"]["members"][0]["equipment_status"])

    async def test_frozen_read_masks_revocation_confirmed_during_cpu_work(self):
        for hot in (False, True):
            self.service._revocations.clear()
            if hot:
                await self.service.read_frozen_snapshot(TIMESTAMP, omit_statistics=True)
            else:
                self.service._frozen_payloads.clear()
            entered, release = asyncio.Event(), asyncio.Event()
            original = self.service._cpu_work.run
            paused = False
            async def delayed(function, *args, **kwargs):
                nonlocal paused
                if not paused:
                    paused = True
                    entered.set()
                    await release.wait()
                return await original(function, *args, **kwargs)
            with patch.object(self.service._cpu_work, "run", delayed):
                task = asyncio.create_task(self.service.read_frozen_snapshot(TIMESTAMP, omit_statistics=True))
                await asyncio.wait_for(entered.wait(), 2)
                key = self.service._key(TIMESTAMP, SCOPE, MEMBER_REVISION)
                self.service._revoke(key, SCOPE, self.stats.view["members"][0], "binding_invalid")
                release.set()
                payload = await task
            self.assertEqual("binding_invalid", payload["equipment_view"]["members"][0]["equipment_status"])

    async def test_dynamic_copy_includes_revocation_confirmed_during_copy(self):
        entered, release = asyncio.Event(), asyncio.Event()
        original = self.service._cpu_work.run
        async def delayed(function, *args, **kwargs):
            if function is deepcopy:
                entered.set()
                await release.wait()
            return await original(function, *args, **kwargs)
        with patch.object(self.service._cpu_work, "run", delayed):
            task = asyncio.create_task(self.service.read_dynamic_view(timestamp=TIMESTAMP,
                expected_member_revision=MEMBER_REVISION, expected_frozen_source="local_win_v2"))
            await asyncio.wait_for(entered.wait(), 2)
            key = self.service._key(TIMESTAMP, SCOPE, MEMBER_REVISION)
            self.service._revoke(key, SCOPE, self.stats.view["members"][0], "binding_invalid")
            release.set()
            result = await task
        self.assertEqual("binding_invalid", result["revocations"][0]["reason"])

    async def test_dynamic_copy_cannot_publish_previous_scope_after_switch(self):
        entered, release = asyncio.Event(), asyncio.Event()
        original = self.service._cpu_work.run
        async def delayed(function, *args, **kwargs):
            if function is deepcopy:
                entered.set()
                await release.wait()
            return await original(function, *args, **kwargs)
        with patch.object(self.service._cpu_work, "run", delayed):
            task = asyncio.create_task(self.service.read_dynamic_view(timestamp=TIMESTAMP,
                expected_member_revision=MEMBER_REVISION, expected_frozen_source="local_win_v2"))
            await asyncio.wait_for(entered.wait(), 2)
            self.service.scope = {**SCOPE, "season_id": "changed-scope"}
            release.set()
            result = await task
        self.assertTrue(result["retired"])
        self.assertFalse(result["overlay_enabled"])
        self.assertIsNone(result["view"])
        self.assertNotIn("unchanged", result)


class RecordingCollection:
    def __init__(self, collection):
        self.collection = collection
        self.projections = []
    async def find_one(self, query, *args, **kwargs):
        self.projections.append(args[0] if args else None)
        return await self.collection.find_one(query, *args, **kwargs)


@unittest.skipUnless(os.getenv("JJC_TEST_MONGO_URI"), "requires explicit isolated local Mongo")
class MongoViewMemo(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import uuid
        uri = os.environ["JJC_TEST_MONGO_URI"]
        if uri != "mongodb://127.0.0.1:27029/":
            raise ValueError("only dedicated local test Mongo is allowed")
        self.client = AsyncIOMotorClient(uri, serverSelectionTimeoutMS=1500)
        self.db = self.client["jjc_perf_test_" + uuid.uuid4().hex]
        self.doc = deepcopy(RouteStats().summary)
        await self.db.jjc_ranking_stat_summaries.insert_one(self.doc)
        self.collection = RecordingCollection(self.db.jjc_ranking_stat_summaries)
        self.now = 0
        self.memo = ValidatedEquipmentViewCache(ttl=60, monotonic=lambda: self.now)
        self.repo = JjcRankingStatsRepo(db=SimpleNamespace(jjc_ranking_stat_summaries=self.collection),
            suppress_errors=False, view_cache=self.memo)
    async def asyncTearDown(self):
        await self.client.drop_database(self.db.name)
        self.client.close()

    async def test_hot_reads_exclude_bodies_and_return_independent_views(self):
        cold = await self.repo.load_frozen_equipment_context(TIMESTAMP)
        full_reads = self.collection.projections.count(None)
        cold["frozen_view"]["members"].clear()
        hot = await self.repo.load_frozen_equipment_context(TIMESTAMP)
        latest = await self.repo.get_latest_current_summary(SCOPE)
        self.assertGreater(len(hot["members"]), 0)
        self.assertEqual(TIMESTAMP, latest["timestamp"])
        self.assertEqual(full_reads, self.collection.projections.count(None))
        self.assertTrue(all(p is None or p.get("equipment_view.members") == 0 for p in self.collection.projections))

    async def test_metadata_mutation_cannot_reuse_validity_or_projection(self):
        await self.repo.load_frozen_equipment_context(TIMESTAMP)
        await self.db.jjc_ranking_stat_summaries.update_one({"timestamp": TIMESTAMP}, {"$set": {"equipment_complete": False}})
        with self.assertRaises(EquipmentSnapshotError):
            await self.repo.load_frozen_equipment_context(TIMESTAMP)

    async def test_view_metadata_is_part_of_key_and_cache_expires(self):
        one = await self.repo.load_frozen_equipment_context(TIMESTAMP)
        await self.db.jjc_ranking_stat_summaries.update_one({"timestamp": TIMESTAMP},
            {"$inc": {"equipment_view.checked_at": 1, "equipment_view.completed_at": 1}})
        two = await self.repo.load_frozen_equipment_context(TIMESTAMP)
        self.assertEqual(one["frozen_view"]["checked_at"]+1, two["frozen_view"]["checked_at"])
        n = self.collection.projections.count(None)
        self.now += 61
        await self.repo.load_frozen_equipment_context(TIMESTAMP)
        self.assertEqual(n+1, self.collection.projections.count(None))

    async def test_delete_and_reinsert_same_timestamp_never_returns_stale_document(self):
        await self.repo.load_frozen_equipment_context(TIMESTAMP)
        await self.db.jjc_ranking_stat_summaries.delete_many({})
        self.assertIsNone(await self.repo.load_frozen_equipment_context(TIMESTAMP))
        self.doc.pop("_id")
        self.doc["generated_at"] += 5
        await self.db.jjc_ranking_stat_summaries.insert_one(self.doc)
        actual = await self.repo.load_frozen_equipment_context(TIMESTAMP)
        self.assertEqual(self.doc["generated_at"], actual["summary"]["generated_at"])

    async def test_bounded_cache_has_lru_eviction(self):
        for number in range(8):
            doc = deepcopy(self.doc)
            doc["_id"] = number
            self.memo.put(doc, doc["equipment_view"])
        self.assertEqual(4, len(self.memo._entries))
        old = deepcopy(self.doc); old["_id"] = 0
        self.assertIsNone(self.memo.get(old))

    async def test_latest_cold_second_read_consumes_remaining_total_budget(self):
        # Four local clock readings: light IO .8s + full IO/validation .8s.
        fake_clock = SimpleNamespace(monotonic=iter((0, .8, .8, 1.6)).__next__)
        with patch("src.storage.mongo_repos.jjc_ranking_stats_repo.time", fake_clock):
            with self.assertRaises(EquipmentSnapshotError):
                await self.repo.get_latest_current_summary(SCOPE)


class WorkOwnership(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_waiter_keeps_actual_thread_slot_until_drained(self):
        import threading
        from src.utils.jjc_equipment_work import BoundedEquipmentWork, EquipmentWorkBusy
        work = BoundedEquipmentWork(limit=1)
        entered, release = threading.Event(), threading.Event()
        def blocked():
            entered.set()
            release.wait(5)
        task = asyncio.create_task(work.run(blocked))
        while not entered.is_set():
            await asyncio.sleep(0.001)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        try:
            with self.assertRaises(EquipmentWorkBusy):
                await work.run(lambda: None)
            close = asyncio.create_task(work.close())
            await asyncio.sleep(0)
            self.assertFalse(close.done())
        finally:
            release.set()
        await close
        self.assertFalse(work.tasks)


class ImportTimeWork(unittest.TestCase):
    def test_constructed_before_asyncio_run_can_queue_on_runtime_loop(self):
        import time
        from src.utils.jjc_equipment_work import BoundedEquipmentWork
        work = BoundedEquipmentWork(limit=1, max_pending=8)
        async def run():
            values = await asyncio.gather(*(work.run(lambda value=i: (time.sleep(0.005), value)[1])
                for i in range(6)))
            self.assertEqual(list(range(6)), values)
            await work.close()
            self.assertFalse(work.tasks)
        asyncio.run(run())
