"""Ranking-only reuse preserves the forced query and publication contracts."""
import asyncio
import copy
from datetime import datetime, timezone
import unittest
from unittest.mock import AsyncMock, patch

from bson.int64 import Int64

from src.domain.role_identity import (
    ranking_identity_binding, same_identity_value, same_ranking_identity,
)
from src.services.jx3.jjc_kungfu_policy import KungfuPolicy, make_scope
from tests import test_jjc_kungfu_refresh as fixtures


class RankingIdentityBindingTests(unittest.TestCase):
    def setUp(self):
        self.identity = {
            "_id": "fixture-role", "identity_key": "global_id:123", "global_id": 123,
            "global_role_id": "SK01-fixture", "server": "fixture-server", "name": "fixture-name",
            "zone": "fixture-zone", "role_id": "456", "game_role_id": "456",
            "role_info_source": "indicator", "global_role_id_refresh_source": "indicator_replay_verified",
            "global_role_id_refreshed_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        }

    def test_binding_ignores_ordinary_observations_and_valid_verified_time_updates(self):
        before = ranking_identity_binding(self.identity)
        changed = copy.deepcopy(self.identity)
        for field in ("updated_at", "profile_observed_at", "role_info_updated_at",
                      "role_info_observed_match_time", "global_role_id_refreshed_at"):
            changed[field] = datetime(2026, 2, 1, tzinfo=timezone.utc)
            self.assertTrue(same_ranking_identity(changed, self.identity), field)
        self.assertEqual(before, ranking_identity_binding(changed))

    def test_each_semantic_field_and_source_change_is_rejected(self):
        for field in ("_id", "identity_key", "global_id", "global_role_id", "server", "name",
                      "zone", "role_id", "game_role_id", "role_info_source",
                      "global_role_id_refresh_source"):
            with self.subTest(field=field):
                self.assertFalse(same_ranking_identity({**self.identity, field: "changed"}, self.identity))

    def test_protection_state_is_not_a_general_required_qualification(self):
        ordinary = {"_id": "fixture-role", "server": "fixture-server"}
        self.assertTrue(same_ranking_identity({**ordinary, "updated_at": 2}, ordinary))
        for stamp in (None, "2026-01-01", 1, True):
            with self.subTest(stamp=stamp):
                self.assertFalse(same_ranking_identity(
                    {**self.identity, "global_role_id_refreshed_at": stamp}, self.identity))
        missing = copy.deepcopy(self.identity)
        missing.pop("global_role_id_refreshed_at")
        self.assertFalse(same_ranking_identity(missing, self.identity))

    def test_absent_null_bool_integer_and_bson_types_keep_their_meanings(self):
        self.assertFalse(same_ranking_identity({"_id": "role", "global_id": None}, {"_id": "role"}))
        self.assertFalse(same_ranking_identity({"global_id": True}, {"global_id": 1}))
        self.assertFalse(same_ranking_identity({"global_id": "1"}, {"global_id": 1}))
        self.assertTrue(same_ranking_identity({"global_id": Int64(1)}, {"global_id": 1}))
        self.assertTrue(same_identity_value({"nested": [Int64(1)]}, {"nested": [1]}))
        self.assertFalse(same_identity_value({"nested": [True]}, {"nested": [1]}))
        self.assertFalse(same_ranking_identity(None, self.identity))

    def test_binding_does_not_retain_mutable_input_values(self):
        malformed = {"_id": "role", "global_id": [1]}
        binding = ranking_identity_binding(malformed)
        malformed["global_id"].append(2)
        self.assertEqual(binding["global_id"], [1])


class RankingRefreshReuseTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        fixtures.RefreshServiceTests.setUp(self)
        self.queue.register = AsyncMock()
        self.queue.claim_identity = AsyncMock(return_value=copy.deepcopy(self.task))

    async def publish(self, *args):
        return await fixtures.RefreshServiceTests.publish(self, *args)

    def cached(self, **updates):
        return {**self.policy.scope, "name": "冰心诀", "kungfu_id": 10081,
                "source": "match_history", "requested_at": self.now - 2,
                "verified_at": self.now - 1, "publish_version": 6, **updates}

    async def query(self, identity=None, *, reuse=True, policy=None):
        return await self.service.query_now_outcome(
            copy.deepcopy(self.identity) if identity is None else identity,
            ranking_policy=self.policy if policy is None else policy, allow_cache_reuse=reuse)

    def assert_no_reservation(self):
        self.queue.register.assert_not_awaited()
        self.queue.claim_identity.assert_not_awaited()
        self.queue.complete.assert_not_awaited()
        self.client.query.assert_not_awaited()
        self.roles.publish_jjc_kungfu_if_newer.assert_not_awaited()

    async def test_reuse_returns_real_cache_without_display_or_task_generation(self):
        self.identity["jjc_kungfu"] = self.cached(
            display_packet={"publish_version": 5}, display_attempt={"publish_version": 5})
        result = await self.query()
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["acquisition"], "cache")
        self.assertEqual(result["scope"], self.policy.scope)
        self.assertIsNone(result["generation"])
        self.assertEqual(result["result"]["verified_at"], self.now - 1)
        self.assertEqual(result["result"]["publish_version"], 6)
        self.assertNotIn("display_packet", result["result"])
        self.assertNotIn("display_attempt", result["result"])
        self.assert_no_reservation()

    async def test_waiting_for_execution_lock_sees_background_cache(self):
        initial = copy.deepcopy(self.identity)
        async with self.service._execution_position():
            pending = asyncio.create_task(self.query(initial))
            await asyncio.sleep(0)
            self.roles.get_by_id.assert_not_awaited()
            self.identity["updated_at"] = 20
            self.identity["jjc_kungfu"] = self.cached()
        result = await pending
        self.assertEqual(result["acquisition"], "cache")
        self.assert_no_reservation()

    async def test_rank_force_and_default_force_still_query_with_fresh_cache(self):
        self.identity["jjc_kungfu"] = self.cached()
        result = await self.query(reuse=False)
        self.assertEqual(result["status"], "success")
        self.assertNotEqual(result.get("acquisition"), "cache")
        self.task.update(generation=8)
        self.queue.claim_identity.return_value = copy.deepcopy(self.task)
        result = await self.service.query_now(copy.deepcopy(self.identity))
        self.assertEqual(result["publish_version"], 8)
        self.assertEqual(self.client.query.await_count, 2)
        self.assertEqual(self.queue.claim_identity.await_count, 2)

    async def test_stale_cache_can_be_reused_without_changing_its_timestamp(self):
        frozen = KungfuPolicy(self.policy.scope, refresh_seconds=10, max_stale_seconds=20)
        self.identity["jjc_kungfu"] = self.cached(verified_at=self.now - 15, requested_at=self.now - 16)
        self.service.cooldown_until = self.now + 100
        outcome = await self.query(policy=frozen)
        self.assertEqual(outcome["acquisition"], "cache")
        self.assertEqual(frozen.evaluate(outcome["result"], self.now)["freshness"], "stale")
        self.assertEqual(outcome["result"]["verified_at"], self.now - 15)
        self.assert_no_reservation()

    async def test_invalid_publication_version_stays_integrity_failure(self):
        for version in (None, True, 0):
            with self.subTest(version=version):
                self.identity["jjc_kungfu"] = self.cached(publish_version=version)
                outcome = await self.query()
                self.assertEqual(outcome["status"], "integrity_failure")
                self.assertEqual(outcome["reason"], "invalid_publication_schema")
        self.assert_no_reservation()

    async def test_reuse_requires_explicit_ranking_policy(self):
        with self.assertRaises(ValueError):
            await self.service.query_now_outcome(self.identity, allow_cache_reuse=True)
        self.assert_no_reservation()

    async def test_changed_identity_or_source_is_rejected_before_reservation(self):
        initial = copy.deepcopy(self.identity)
        for field in ("name", "global_id", "global_role_id", "identity_key", "role_info_source"):
            with self.subTest(field=field):
                self.identity[field] = "different"
                outcome = await self.query(initial)
                self.assertEqual(outcome["status"], "identity_changed")
                self.identity = copy.deepcopy(initial)
        self.assert_no_reservation()

    async def test_observation_only_change_can_continue_to_live_query(self):
        initial = copy.deepcopy(self.identity)
        self.identity["updated_at"] = 20
        self.identity["profile_observed_at"] = 21
        outcome = await self.query(initial)
        self.assertEqual(outcome["status"], "success")
        self.client.query.assert_awaited_once()

    async def test_scope_change_while_waiting_for_lock_stops_before_read(self):
        async with self.service._execution_position():
            pending = asyncio.create_task(self.query())
            await asyncio.sleep(0)
            self.service.policy = KungfuPolicy(make_scope("other-season", 200))
        outcome = await pending
        self.assertEqual(outcome["status"], "scope_changed")
        self.roles.get_by_id.assert_not_awaited()
        self.assert_no_reservation()

    async def test_initial_binding_is_frozen_before_waiting_for_lock(self):
        async with self.service._execution_position():
            pending = asyncio.create_task(self.service.query_now_outcome(
                self.identity, ranking_policy=self.policy, allow_cache_reuse=True))
            await asyncio.sleep(0)
            self.identity["name"] = "renamed-while-waiting"
        outcome = await pending
        self.assertEqual(outcome["status"], "identity_changed")
        self.assert_no_reservation()

    async def test_scope_change_during_read_cannot_return_old_scope_cache(self):
        self.identity["jjc_kungfu"] = self.cached()
        async def read(_):
            self.service.policy = KungfuPolicy(make_scope("other-season", 200))
            return copy.deepcopy(self.identity)
        self.roles.get_by_id.side_effect = read
        outcome = await self.query()
        self.assertEqual(outcome["status"], "scope_changed")
        self.assert_no_reservation()

    async def test_scope_policy_failure_is_structured_and_cannot_reuse_cache(self):
        self.identity["jjc_kungfu"] = self.cached()
        def invalid():
            raise ValueError("fixture policy unavailable")
        self.service.policy = invalid
        outcome = await self.query()
        self.assertEqual((outcome["status"], outcome["reason"]), ("scope_changed", "scope_unavailable"))
        self.assert_no_reservation()

    async def test_frozen_cache_age_policy_survives_refresh_interval_changes(self):
        frozen = KungfuPolicy(self.policy.scope, refresh_seconds=10, max_stale_seconds=20)
        self.identity["jjc_kungfu"] = self.cached(verified_at=self.now - 30, requested_at=self.now - 31)
        result = await self.query(policy=frozen)
        self.assertEqual(result["status"], "success")
        self.assertNotEqual(result.get("acquisition"), "cache")
        self.client.query.assert_awaited_once()

    async def test_invalid_cache_scope_directory_and_times_do_not_reuse(self):
        for changes in ({"season_id": "other"}, {"kungfu_id": 10080}, {"verified_at": True},
                        {"verified_at": self.now + 1}, {"requested_at": self.now + 1}):
            with self.subTest(changes=changes):
                self.setUp()
                self.identity["jjc_kungfu"] = self.cached(**changes)
                result = await self.query()
                self.assertEqual(result["status"], "success")
                self.assertNotEqual(result.get("acquisition"), "cache")
                self.client.query.assert_awaited_once()

    async def test_missing_failed_and_timed_out_reads_never_reserve(self):
        for error, reason in ((None, "identity_missing"), (OSError("fixture read failed"), "identity_read_failed")):
            with self.subTest(reason=reason):
                self.roles.get_by_id.side_effect = error
                self.roles.get_by_id.return_value = None
                outcome = await self.query()
                self.assertEqual((outcome["status"], outcome["reason"]), ("identity_read_failed", reason))
        async def stalled(_):
            await asyncio.Event().wait()
        self.roles.get_by_id.side_effect = stalled
        with patch("src.services.jx3.jjc_kungfu_refresh._RANKING_READ_TIMEOUT_SECONDS", 0.01):
            outcome = await self.query()
        self.assertEqual((outcome["status"], outcome["reason"]), ("identity_read_failed", "identity_read_timeout"))
        self.assert_no_reservation()

    async def test_cancellation_during_rank_read_propagates_without_reservation(self):
        entered = asyncio.Event()
        async def stalled(_):
            entered.set()
            await asyncio.Event().wait()
        self.roles.get_by_id.side_effect = stalled
        pending = asyncio.create_task(self.query())
        await entered.wait()
        pending.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await pending
        self.assert_no_reservation()

    async def test_cancellation_while_waiting_for_lock_does_not_read_or_reserve(self):
        async with self.service._execution_position():
            pending = asyncio.create_task(self.query())
            await asyncio.sleep(0)
            pending.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await pending
        self.roles.get_by_id.assert_not_awaited()
        self.assert_no_reservation()
