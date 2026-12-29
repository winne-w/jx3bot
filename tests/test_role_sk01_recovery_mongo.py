import asyncio
import os
import unittest
from unittest.mock import AsyncMock, patch

from tests import test_role_identity_recovery_mongo as base
from tests.test_jjc_sk01_recovery import NEW


def rotate_process(uri, name, before, when, barrier, queue):
    async def worker():
        client = base.AsyncIOMotorClient(base.checked_test_uri(uri), tz_aware=True)
        try:
            repo = base.RoleIdentityRepo(db=client[name])
            await asyncio.to_thread(barrier.wait, 10)
            result = await repo.replace_sk01_if_unchanged(
                before, global_role_id=NEW, observed_at=when, evidence_match_id=3)
            queue.put(bool(result))
        finally:
            client.close()
    asyncio.run(worker())


@unittest.skipUnless(os.environ.get("JJC_TEST_MONGO_URI"), "isolated Mongo required")
class RotationMongo(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = base.TestQueryIdRecoveryMongo.asyncSetUp
    asyncTearDown = base.TestQueryIdRecoveryMongo.asyncTearDown

    async def rotate(self):
        return await self.repo.replace_sk01_if_unchanged(
            self.before, global_role_id=NEW, observed_at=self.observed_at, evidence_match_id=3)

    async def test_legacy_locator_conflicts_before_write(self):
        zone, rid = self.before["zone"], self.before["game_role_id"]
        for fields in ({"zone": zone, "role_id": rid}, {"identity_key": f"game:{zone}:{rid}"}):
            with self.subTest(fields=fields):
                other = await self.db.role_identities.insert_one(dict(fields, global_id="999", name="other"))
                try:
                    self.assertFalse(await self.rotate())
                    self.assertEqual(await self.db.role_identities.find_one({"_id": self.before["_id"]}), self.before)
                    self.assertEqual(await self.db.role_identities_history.count_documents({}), 0)
                    self.assertEqual(await self.db.role_identity_changes.count_documents({}), 0)
                finally:
                    await self.db.role_identities.delete_one({"_id": other.inserted_id})

    async def test_legacy_locator_appearing_during_cas_rolls_back(self):
        original = type(self.repo)._archive_profile_snapshot

        async def insert_competitor(repo, *args, **kwargs):
            archived = await original(repo, *args, **kwargs)
            await self.db.role_identities.insert_one({
                "zone": self.before["zone"], "role_id": self.before["game_role_id"], "global_id": "999"})
            return archived

        with patch.object(type(self.repo), "_archive_profile_snapshot", insert_competitor):
            self.assertFalse(await self.rotate())
        self.assertEqual(await self.db.role_identities.find_one({"_id": self.before["_id"]}), self.before)
        self.assertEqual(await self.db.role_identity_changes.count_documents({}), 0)

    async def test_two_processes(self):
        import multiprocessing
        ctx = multiprocessing.get_context("spawn")
        barrier, queue = ctx.Barrier(2), ctx.Queue()
        children = [ctx.Process(target=rotate_process, args=(
            self.uri, self.db_name, self.before, self.observed_at, barrier, queue)) for _ in range(2)]
        try:
            for child in children:
                child.start()
            for child in children:
                await asyncio.to_thread(child.join, 20)
                self.assertEqual(child.exitcode, 0)
            self.assertEqual(sum(queue.get(timeout=2) for _ in children), 1)
            self.assertEqual(await self.db.role_identity_changes.count_documents({}), 1)
        finally:
            for child in children:
                if child.is_alive():
                    child.terminate()
                    child.join(3)
            queue.close()

    async def test_contention_and_rollback(self):
        results = await asyncio.gather(self.rotate(), self.rotate())
        self.assertEqual(sum(map(bool, results)), 1)
        after = next(filter(bool, results))
        self.assertEqual(after["global_role_id"], NEW)
        self.assertEqual(after["person_id"], self.before["person_id"])
        self.assertEqual(await self.db.role_identity_changes.count_documents({"change_type":"token_rotated"}), 1)
        self.assertEqual(await self.db.role_identities_history.count_documents({}), 1)
        self.assertTrue(await self.repo.rollback_sk01_if_unchanged(after, self.before))
        self.assertEqual(await self.db.role_identities.find_one({}), self.before)

    async def test_foreground_end_to_end(self):
        import config
        from unittest.mock import Mock
        from tests.test_jjc_sk01_recovery import packets
        from src.services.jx3.jjc_cache_repo import JjcCacheRepo
        from src.services.jx3.jjc_ranking_inspect import JjcRankingInspectService
        from src.storage.mongo_repos.jjc_inspect_repo import JjcInspectRepo

        role, indicator, history, replay = packets()
        role.update(_id=self.before["_id"], normalized_server=role["server"], normalized_name=role["name"])
        await self.db.role_identities.replace_one({"_id": role["_id"]}, role)
        await self.db.jjc_match_detail.insert_one({"match_id": 3, "data": {"replay": replay}})
        calls = []

        class Client:
            async def request(self, endpoint, params, **kwargs):
                calls.append(endpoint)
                return {"role_indicator": indicator, "match_history": history, "match_replay": replay}[endpoint]

        service = JjcRankingInspectService(
            ranking_service=Mock(), kungfu_cache_repo=JjcCacheRepo(60, 60, db=self.db),
            match_history_client=Mock(), match_detail_client=Mock(), match_replay_client=Mock(),
            cache_repo=JjcInspectRepo(db=self.db), tuilan_request=Mock(), role_indicator_fetcher=Mock(),
            kungfu_pinyin_to_chinese={}, role_identity_repo=self.repo, current_season="test",
            season_start_time=100, foreground_client=Client())
        query = dict(server=role["server"], name=role["name"])
        for original, enabled in [(0, 0), (0, 1), (1, 0), (1, 1)]:
            calls.clear()
            with patch.object(config, "JJC_ROLE_IDENTITY_RECOVERY_ENABLED", original), \
                    patch.object(config, "JJC_SK01_RECOVERY_ENABLED", enabled):
                result = await service.get_role_indicator(**query)
                if not (original and enabled):
                    self.assertEqual(result["message"], "indicator_identity_conflict")
                    self.assertEqual(calls, ["role_indicator"])
                    continue
                self.assertFalse(result.get("error"), result)
                self.assertEqual(calls, ["role_indicator", "match_history", "match_history",
                                         "role_indicator"])
                cached = await service.get_role_indicator(**query)
                self.assertFalse(cached.get("error"), cached)
                self.assertEqual(len(calls), 4)
                self.assertEqual(cached["identity"]["global_role_id"], NEW)
        self.assertEqual(await self.db.role_identity_changes.count_documents({}), 1)
        self.assertEqual(await self.db.role_identities_history.count_documents({}), 1)

    async def test_stale_and_later_update(self):
        before = self.before
        await self.db.role_identities.update_one({"_id": before["_id"]}, {"$set": {"name": "changed"}})
        self.assertFalse(await self.rotate())
        self.assertEqual(await self.db.role_identity_changes.count_documents({}), 0)

    async def test_reverse_and_event_retry(self):
        from src.storage.mongo_repos.role_identity_changes_repo import RoleIdentityChangesRepo
        original = RoleIdentityChangesRepo.record_change
        count = []

        async def retry(repo, **kwargs):
            count.append(1)
            await original(repo, **kwargs)
            if len(count) == 1:
                raise RuntimeError("lost ack")

        with patch.object(RoleIdentityChangesRepo, "record_change", retry):
            after = await self.rotate()
        self.assertTrue(after)
        self.assertEqual(len(count), 2)
        self.assertEqual(await self.db.role_identity_changes.count_documents({}), 1)
        from datetime import timedelta
        self.assertFalse(await self.repo.replace_sk01_if_unchanged(
            after, global_role_id=self.before["global_role_id"],
            observed_at=self.observed_at + timedelta(seconds=30), evidence_match_id=3))
        await self.db.role_identities.update_one({"_id": after["_id"]}, {"$set": {"name": "later"}})
        self.assertFalse(await self.repo.rollback_sk01_if_unchanged(after, self.before))

    async def test_archive_conflict(self):
        with patch.object(type(self.repo), "_archive_profile_snapshot", AsyncMock(return_value=False)):
            self.assertFalse(await self.rotate())
        await self.db.role_identities.insert_one({"global_role_id": NEW})
        self.assertFalse(await self.rotate())
        self.assertEqual(await self.db.role_identity_changes.count_documents({}), 0)
