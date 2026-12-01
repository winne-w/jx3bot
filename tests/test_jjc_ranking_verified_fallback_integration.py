import copy
import asyncio
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from bson import ObjectId

from src.infra.tuilan_kungfu_client import KungfuQueryError, TuilanKungfuClient
from src.services.jx3.jjc_kungfu_policy import KungfuPolicy, make_scope
from src.services.jx3.jjc_kungfu_refresh import JjcKungfuRefreshService
from src.services.jx3.jjc_ranking import JjcRankingService
from src.services.jx3.jjc_ranking_local_kungfu import JjcRankingLocalKungfuService
from src.services.jx3.jjc_ranking_equipment import public_equipment_view
from src.services.jx3.jjc_ranking_equipment_view import JjcRankingEquipmentViewService


NOW = 2000000000.0
SCOPE = make_scope("test-season", int(NOW - 30 * 86400))


class RankingVerifiedFallbackIntegrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.identity = {"_id": ObjectId(), "server": "server-a", "name": "role-a", "zone": "zone-a",
                         "role_id": "123", "game_role_id": "123", "global_id": "456"}
        self.member = {**{k: v for k, v in self.identity.items() if k != "_id"},
                       "found": False, "kungfu": None, "kungfu_freshness": "unknown"}
        proof = {"global_id": "456", "scope": SCOPE, "anchor": NOW, "evidence_kind": "local_replay"}
        self.links = SimpleNamespace(resolve=AsyncMock(return_value={
            "status": "verified", "global_id": "456", "ranking_identity_evidence": proof}))
        self.local = SimpleNamespace(resolve=AsyncMock(return_value={**self.member,
            "found": True, "kungfu": "冰心诀", "kungfu_id": 10081,
            "kungfu_freshness": "local_history", "kungfu_source": "local_match_history"}))
        self.direct = SimpleNamespace(query_now_outcome=AsyncMock(return_value={
            "status": "upstream_failure", "reason": "authentication_failed", "auth": True}),
            cooldown_until=0)
        self.identities = SimpleNamespace(get_by_id=AsyncMock(side_effect=lambda _: copy.deepcopy(self.identity)),
            resolve_ranking_identities_batch=AsyncMock(side_effect=lambda _: [copy.deepcopy(self.identity)]))
        self.policy = KungfuPolicy(SCOPE)
        self.service = JjcRankingService(
            arena_time_tag_url="", arena_ranking_url="", match_detail_url="",
            jjc_ranking_cache_duration=3600, kungfu_cache_duration=3600,
            current_season="test-season", current_season_start="1970-01-01",
            kungfu_healer_list=[], kungfu_dps_list=["冰心诀"],
            kungfu_pinyin_to_chinese={"bingxin": "冰心诀"}, tuilan_request=MagicMock(),
            identity_repo=self.identities, kungfu_query_service=self.direct, kungfu_policy=self.policy,
            kungfu_refresh_repo=SimpleNamespace(register=AsyncMock()),
            identity_evidence_service=self.links, local_kungfu_service=self.local)

    async def lookup(self, *, identity_enabled=True, fallback_enabled=True):
        return await self.service._query_ranking_member_with_local_fallback(
            copy.deepcopy(self.member), copy.deepcopy(self.identity), self.policy, NOW,
            identity_enabled=identity_enabled, fallback_enabled=fallback_enabled, round_context={})

    async def test_auth_failure_still_uses_verified_local_history_without_remote_bridge(self):
        result = await self.lookup()
        self.assertTrue(result["found"])
        self.assertEqual(result["kungfu_freshness"], "local_history")
        self.assertFalse(self.links.resolve.call_args.kwargs["allow_remote"])
        self.local.resolve.assert_awaited_once()
        self.service.tuilan_request.assert_not_called()

    async def test_integrity_failure_never_becomes_a_local_success(self):
        self.direct.query_now_outcome.return_value = {"status": "integrity_failure", "reason": "invalid_version"}
        result = await self.lookup()
        self.assertFalse(result["found"])
        self.links.resolve.assert_not_awaited()
        self.local.resolve.assert_not_awaited()

    async def test_identity_changed_during_query_discards_old_context(self):
        self.direct.query_now_outcome.return_value = {"status": "identity_changed", "reason": "identity_changed"}
        self.assertFalse((await self.lookup())["found"])
        self.local.resolve.assert_not_awaited()

    async def test_verified_locator_token_difference_uses_only_read_only_local_evidence(self):
        self.direct.query_now_outcome.return_value = {
            "status": "identity_changed", "reason": "query_token_mismatch"}
        self.member.update(display_identity_id=str(self.identity["_id"]), display_locator={"old": True})
        self.links.resolve.return_value["canonical_identity_id"] = str(self.identity["_id"])
        result = await self.lookup()
        self.assertTrue(result["found"])
        self.assertFalse(self.links.resolve.call_args.kwargs["allow_remote"])
        self.assertIsNone(result["display_identity_id"])
        self.assertNotIn("canonical_identity_id", result["ranking_identity_evidence"])
        self.assertTrue(result["ranking_identity_evidence"]["classification_only"])
        repo = SimpleNamespace(enqueue_ranking_member=AsyncMock())
        self.assertFalse(await self.service._enqueue_ranking_member_for_sync(
            member=result, repo=repo, batch_id="fixture", queue_sync_until_time=int(NOW)))
        repo.enqueue_ranking_member.assert_not_awaited()

    async def test_general_identity_mismatch_still_stops_before_local_evidence(self):
        self.direct.query_now_outcome.return_value = {
            "status": "identity_changed", "reason": "identity_mismatch"}
        self.assertFalse((await self.lookup())["found"])
        self.links.resolve.assert_not_awaited()

    async def test_historical_zone_proof_never_keeps_canonical_write_authority(self):
        self.links.resolve.return_value.update(classification_only=True,
            canonical_identity_id=str(self.identity["_id"]))
        self.member["display_identity_id"] = str(self.identity["_id"])
        result = await self.lookup()
        self.assertTrue(result["found"])
        self.assertIsNone(result["display_identity_id"])
        self.assertNotIn("canonical_identity_id", result["ranking_identity_evidence"])

    async def test_live_success_does_not_get_overwritten_by_history(self):
        self.direct.query_now_outcome.return_value = {"status": "success", "result": {
            **SCOPE, "name": "冰心诀", "kungfu_id": 10081, "source": "indicator",
            "requested_at": NOW - 2, "verified_at": NOW - 1, "publish_version": 1}}
        with patch("src.services.jx3.jjc_ranking.time.time", return_value=NOW):
            result = await self.lookup()
        self.assertTrue(result["found"])
        self.assertEqual(result["kungfu_source"], "indicator")
        self.local.resolve.assert_not_awaited()

    async def test_no_proof_means_no_local_history_even_with_member_global_id(self):
        self.links.resolve.return_value = {"status": "unknown", "reason": "identity_unresolved"}
        self.assertFalse((await self.lookup())["found"])
        self.local.resolve.assert_not_awaited()

    def install_display_client(self, history, *, canonical):
        client = TuilanKungfuClient(clock=lambda: NOW, display_enabled=True,
                                   request_delay=(0, 0), http_client=MagicMock())
        client._request = AsyncMock(side_effect=[{"code": 0, "data": {"role_info": {
            "role_id": "123", "zone": "zone-a", "server": "server-a", "name": "role-a",
            "global_role_id": "SK01-test"}}}, history])
        if canonical:
            task = {"_id": self.identity["_id"], "generation": 2, "scope": SCOPE,
                    "status": "running", "lease_token": "display-attempt", "lease_expires_at": NOW + 90,
                    "consecutive_failures": 0}
            queue = SimpleNamespace(register=AsyncMock(), claim_identity=AsyncMock(return_value=task),
                                    get_by_id=AsyncMock(return_value=task), complete=AsyncMock(return_value=True))
            direct = JjcKungfuRefreshService(self.identities, queue, client, self.policy,
                                           {"bingxin": "冰心诀"}, clock=lambda: NOW)
            self.service = replace(self.service, kungfu_query_service=direct)
        else:
            self.identities.resolve_ranking_identities_batch.side_effect = None
            self.identities.resolve_ranking_identities_batch.return_value = [None]
            self.direct.client = client
            direct = self.direct
        return client, direct

    async def test_display_history_403_and_429_disable_remote_bridge_on_both_entry_paths(self):
        for canonical in (True, False):
            for failure in ({"code": 403, "message": "token expired"}, {"code": 429}):
                with self.subTest(canonical=canonical, failure=failure):
                    self.setUp()
                    client, direct = self.install_display_client(failure, canonical=canonical)
                    with patch("src.infra.tuilan_kungfu_client.maybe_notify_tuilan_auth_error"):
                        actual, _ = await self.statistics(self.ranking())
                    self.assertNotIn("error", actual)
                    self.assertEqual(actual["kungfu_statistics"]["top_50"]["kungfu_cache"]["local_history"], 1)
                    self.assertFalse(self.links.resolve.call_args.kwargs["allow_remote"])
                    self.assertGreaterEqual(direct.cooldown_until, NOW + 300)
                    self.assertEqual(client._request.await_count, 2)

    async def test_display_history_scope_change_blocks_local_fallback_on_both_entry_paths(self):
        for canonical in (True, False):
            with self.subTest(canonical=canonical):
                self.setUp()
                client, _ = self.install_display_client(
                    {"code": 0, "season_id": "wrong-season", "data": []}, canonical=canonical)
                actual, _ = await self.statistics(self.ranking())
                self.assertNotIn("error", actual)
                self.assertEqual(actual["kungfu_statistics"]["top_50"]["total_valid_count"], 0)
                self.links.resolve.assert_not_awaited()
                self.local.resolve.assert_not_awaited()
                self.assertEqual(client._request.await_count, 2)

    async def test_display_history_retry_after_is_respected_on_both_entry_paths(self):
        for canonical in (True, False):
            with self.subTest(canonical=canonical):
                self.setUp()
                client, direct = self.install_display_client(
                    {"code": 429, "retry_after": 400}, canonical=canonical)
                await self.statistics(self.ranking())
                self.assertEqual(NOW + 400, direct.cooldown_until)
                before = client._request.await_count
                with patch("src.services.jx3.jjc_ranking.time.time", return_value=NOW + 301):
                    outcome = await self.service._query_ranking_live_without_publication(self.member, self.policy)
                self.assertEqual("cooldown", outcome["status"])
                self.assertEqual(before, client._request.await_count)

    async def test_pure_realtime_outcome_retains_display_history_auth_and_rate_flags(self):
        for failure, auth, limited in (({"code": 403, "message": "token expired"}, True, False),
                                        ({"code": 429}, False, True)):
            with self.subTest(failure=failure):
                self.setUp()
                client, _ = self.install_display_client(failure, canonical=False)
                with patch("src.services.jx3.jjc_ranking.time.time", return_value=NOW), \
                     patch("src.infra.tuilan_kungfu_client.maybe_notify_tuilan_auth_error"):
                    outcome = await self.service._query_ranking_live_without_publication(self.member, self.policy)
                self.assertEqual(outcome["status"], "no_kungfu")
                self.assertEqual((outcome["auth"], outcome["rate_limited"]), (auth, limited))
                self.assertEqual(client._request.await_count, 2)

    async def test_no_kungfu_without_flags_still_obeys_shared_upstream_cooldown(self):
        self.direct.query_now_outcome.return_value = {"status": "no_kungfu", "reason": "unknown_kungfu"}
        self.direct.cooldown_until = NOW + 300
        with patch("src.services.jx3.jjc_ranking.time.time", return_value=NOW):
            result = await self.lookup()
        self.assertTrue(result["found"])
        self.assertFalse(self.links.resolve.call_args.kwargs["allow_remote"])

    async def test_raw_ranking_global_id_conflict_cannot_be_replaced_by_verified_fallback(self):
        for candidate in (None, "conflicting-profile"):
            with self.subTest(candidate=candidate):
                self.setUp()
                self.identities.resolve_ranking_identities_batch.side_effect = None
                self.identities.resolve_ranking_identities_batch.return_value = [
                    None if candidate is None else copy.deepcopy(self.identity)]
                self.direct.client = SimpleNamespace(query=AsyncMock(side_effect=KungfuQueryError("request_timeout")))
                ranking = self.ranking()
                ranking["data"][0]["personInfo"]["globalId"] = "999"
                actual, _ = await self.statistics(ranking)
                self.assertNotIn("error", actual)
                self.assertEqual(actual["kungfu_statistics"]["top_50"]["total_valid_count"], 0)
                self.assertEqual(self.links.resolve.call_args.args[0]["global_id"], "999")
                self.local.resolve.assert_not_awaited()
                self.direct.query_now_outcome.assert_not_awaited()

    async def test_fallback_does_not_require_remote_identity_switch(self):
        self.assertTrue((await self.lookup(identity_enabled=False))["found"])
        self.assertFalse(self.links.resolve.call_args.kwargs["allow_remote"])

    async def test_legacy_source_is_not_used_for_new_compatibility_statistics(self):
        self.direct.query_now_outcome.return_value = {"status": "cooldown", "reason": "upstream_cooldown"}
        with patch.object(JjcRankingService, "get_user_kungfu", new=AsyncMock(side_effect=AssertionError("legacy"))):
            self.assertTrue((await self.lookup())["found"])

    async def test_whole_statistics_count_local_history_and_preserve_metadata(self):
        ranking = {"cache_time": NOW, "data": [{"personInfo": {
            "server": "server-a", "roleName": "role-a", "zone": "zone-a", "gameRoleId": "123", "score": 2500}}]}
        with patch("src.services.jx3.jjc_ranking.cfg.JJC_RANKING_KUNGFU_CACHE_ENABLED", 1), \
             patch("src.services.jx3.jjc_ranking.cfg.JJC_KUNGFU_REFRESH_ENABLED", 0), \
             patch("src.services.jx3.jjc_ranking.cfg.JJC_RANKING_VERIFIED_IDENTITY_ENABLED", 0), \
             patch("src.services.jx3.jjc_ranking.cfg.JJC_RANKING_LOCAL_KUNGFU_FALLBACK_ENABLED", 1), \
             patch("src.services.jx3.jjc_ranking.cfg.JJC_RANKING_LOCAL_WIN_EQUIPMENT_ENABLED", 0), \
             patch("src.services.jx3.jjc_ranking.time.time", return_value=NOW), \
             patch("src.services.jx3.jjc_ranking.logger", MagicMock()), \
             patch.object(JjcRankingService, "_enqueue_ranking_member_for_sync", new=AsyncMock(return_value=False)):
            actual = await self.service.get_ranking_kungfu_data(ranking)
        self.assertNotIn("error", actual)
        stats = actual["kungfu_statistics"]["top_50"]
        self.assertEqual(stats["kungfu_cache"]["local_history"], 1)
        self.assertEqual(stats["kungfu_cache"]["coverage"], 0)
        self.assertEqual(stats["classification_coverage"], 1)
        details = self.service._build_detail_payloads(actual["kungfu_statistics"])
        member = next(d for d in details if d["range"] == "top_50" and d["lane"] == "dps")["members"][0]
        self.assertEqual(member["classification_metadata_version"], 1)
        self.assertEqual(member["kungfu_freshness"], "local_history")

    async def test_concurrent_identity_change_during_history_read_is_not_published(self):
        self.identities.get_by_id.side_effect = [copy.deepcopy(self.identity), {**self.identity, "name": "new-name"}]
        result = await self.lookup()
        self.assertFalse(result["found"])
        self.assertEqual(result["kungfu_unknown_reason"], "identity_changed")

    async def test_observation_updates_during_real_local_vote_keep_historical_result(self):
        observed = datetime(2030, 1, 1, tzinfo=timezone.utc)
        self.identity.update(global_role_id_refresh_source="indicator_replay_verified",
                             global_role_id_refreshed_at=observed, role_info_source="indicator")
        history = self.real_local_history()
        observation = copy.deepcopy(history.read_recent_wins.return_value)
        entered, release = asyncio.Event(), asyncio.Event()
        async def blocked(*args):
            entered.set()
            await release.wait()
            return observation
        history.read_recent_wins.side_effect = blocked
        with patch("src.services.jx3.jjc_ranking.time.time", return_value=NOW):
            pending = asyncio.create_task(self.lookup())
            try:
                await asyncio.wait_for(entered.wait(), 2)
                self.identity.update(updated_at=observed + timedelta(seconds=1),
                    profile_observed_at=NOW, role_info_updated_at=NOW,
                    role_info_observed_match_time=int(NOW),
                    global_role_id_refreshed_at=observed + timedelta(seconds=1))
            finally:
                release.set()
            result = await asyncio.wait_for(pending, 2)
        self.assertTrue(result["found"])
        self.assertEqual(result["kungfu_freshness"], "local_history")
        self.assertEqual(result["kungfu_history_evidence"]["winning_count"], 3)
        self.assertTrue(result["ranking_identity_evidence"]["read_only"])
        self.assertIsNone(result["kungfu_verified_at"])
        self.assertIsNone(result["kungfu_publish_version"])
        history.read_recent_wins.assert_awaited_once_with("456", SCOPE, NOW)
        self.direct.query_now_outcome.assert_awaited_once()

    async def test_identity_read_error_after_local_vote_is_not_identity_changed(self):
        history = self.real_local_history()
        observation = copy.deepcopy(history.read_recent_wins.return_value)
        entered, release = asyncio.Event(), asyncio.Event()
        async def blocked(*args):
            entered.set()
            await release.wait()
            return observation
        history.read_recent_wins.side_effect = blocked
        pending = asyncio.create_task(self.lookup())
        try:
            await asyncio.wait_for(entered.wait(), 2)
            self.identities.get_by_id.side_effect = OSError("fixture identity read unavailable")
        finally:
            release.set()
        result = await asyncio.wait_for(pending, 2)
        self.assertFalse(result["found"])
        self.assertEqual(result["kungfu_freshness"], "unknown")
        self.assertEqual(result["kungfu_unknown_reason"], "identity_read_failed")
        self.assertNotEqual(result["kungfu_unknown_reason"], "identity_changed")
        history.read_recent_wins.assert_awaited_once()
        self.links.resolve.assert_awaited_once()
        self.direct.query_now_outcome.assert_awaited_once()

    def ranking(self, **metadata):
        return {"cache_time": NOW, "data": [{"personInfo": {
            "server": "server-a", "roleName": "role-a", "zone": "zone-a",
            "gameRoleId": "123", "score": 2500}}], **metadata}

    async def statistics(self, ranking, *, cache=0, equipment=0):
        flags = {"JJC_RANKING_KUNGFU_CACHE_ENABLED": cache,
                 "JJC_KUNGFU_REFRESH_ENABLED": 0,
                 "JJC_RANKING_VERIFIED_IDENTITY_ENABLED": 1,
                 "JJC_RANKING_LOCAL_KUNGFU_FALLBACK_ENABLED": 1,
                 "JJC_RANKING_LOCAL_WIN_EQUIPMENT_ENABLED": equipment}
        with ExitStack() as stack:
            for flag, value in flags.items():
                stack.enter_context(patch("src.services.jx3.jjc_ranking.cfg." + flag, value))
            stack.enter_context(patch("src.services.jx3.jjc_ranking.time.time", return_value=NOW))
            stack.enter_context(patch("src.services.jx3.jjc_ranking.logger", MagicMock()))
            # Inject the queue boundary; execute the actual enqueue guard.
            queue = SimpleNamespace(enqueue_ranking_member=AsyncMock(return_value=None))
            stack.enter_context(patch("src.services.jx3.jjc_ranking.JjcSyncRepo", return_value=queue))
            result = await self.service.get_ranking_kungfu_data(ranking)
        return result, queue

    def real_local_history(self):
        history = SimpleNamespace(read_recent_wins=AsyncMock(return_value={
            "status": "ok", "samples": [
                {"match_id": 100 + n, "match_time": NOW - n - 1,
                 "kungfu": "冰心诀", "kungfu_id": 10081, "roster_complete": True} for n in range(3)],
            "window_start": NOW - 14 * 86400, "window_end": NOW,
            "observed_from": NOW, "observed_to": NOW,
            "fingerprint": "historical-vote-observation"}))
        self.service = replace(self.service, local_kungfu_service=JjcRankingLocalKungfuService(history, clock=lambda: NOW))
        return history

    async def test_cache_disabled_runs_live_failure_proof_and_real_local_vote_chain(self):
        # A fresh cached classification must still be bypassed with the switch off.
        self.identity["jjc_kungfu"] = {**SCOPE, "name": "冰心诀", "kungfu_id": 10081,
            "source": "indicator", "requested_at": NOW - 2, "verified_at": NOW - 1, "publish_version": 1}
        history = self.real_local_history()
        task = {"_id": self.identity["_id"], "generation": 2, "scope": SCOPE,
                "status": "running", "lease_token": "direct-attempt", "lease_expires_at": NOW + 90,
                "consecutive_failures": 0}
        refresh_queue = SimpleNamespace(register=AsyncMock(),
            claim_identity=AsyncMock(return_value=task), complete=AsyncMock(return_value=True),
            get_by_id=AsyncMock(return_value=task))
        client = SimpleNamespace(query=AsyncMock(side_effect=KungfuQueryError("authentication_failed", auth=True)))
        direct = JjcKungfuRefreshService(self.identities, refresh_queue, client, self.policy,
                                        {"bingxin": "冰心诀"}, clock=lambda: NOW)
        self.service = replace(self.service, kungfu_query_service=direct)
        with patch.object(JjcRankingService, "get_user_kungfu", new=AsyncMock(side_effect=AssertionError("legacy"))):
            actual, _ = await self.statistics(self.ranking(), cache=0)
        self.assertNotIn("error", actual)
        client.query.assert_awaited_once()
        refresh_queue.claim_identity.assert_awaited_once()
        refresh_queue.complete.assert_awaited_once()
        self.links.resolve.assert_awaited_once()
        self.assertFalse(self.links.resolve.call_args.kwargs["allow_remote"])
        history.read_recent_wins.assert_awaited_once_with("456", SCOPE, NOW)
        counts = actual["kungfu_statistics"]["top_50"]
        self.assertEqual(counts["kungfu_cache"]["local_history"], 1)
        self.assertEqual(counts["kungfu_cache"]["fresh"], 0)
        self.assertEqual(counts["classification_coverage"], 1)

    async def test_explicit_historical_tag_keeps_the_legacy_query_path(self):
        legacy = AsyncMock(return_value={**self.member, "found": True, "kungfu": "冰心诀", "kungfu_id": 10081})
        with patch.object(JjcRankingService, "get_user_kungfu", new=legacy):
            actual, _ = await self.statistics(self.ranking(explicit_tag=True), cache=1, equipment=1)
        self.assertNotIn("error", actual)
        self.assertEqual(actual["ranking_display_kind"], "historical")
        self.assertNotIn("equipment_view", actual)
        legacy.assert_awaited_once()
        self.direct.query_now_outcome.assert_not_awaited()
        self.links.resolve.assert_not_awaited()
        self.local.resolve.assert_not_awaited()

    async def test_read_only_link_without_canonical_identity_never_enqueues(self):
        queue = SimpleNamespace(enqueue_ranking_member=AsyncMock())
        member = {**self.member, "ranking_identity_evidence": {
            "read_only": True, "global_id": "456", "scope": SCOPE, "anchor": NOW}}
        queued = await self.service._enqueue_ranking_member_for_sync(
            member=member, repo=queue, batch_id="test-batch", queue_sync_until_time=int(NOW + 1))
        self.assertFalse(queued)
        queue.enqueue_ranking_member.assert_not_awaited()

    async def test_stale_locator_same_global_identity_cannot_restore_binding_or_enqueue(self):
        self.real_local_history()
        self.identity["name"] = "previous-name"
        self.member.update(display_identity_id=str(self.identity["_id"]),
                           display_locator={"name": "previous-name", "server": "server-a"})
        proof = self.links.resolve.return_value
        proof["canonical_identity_id"] = str(self.identity["_id"])
        proof["ranking_identity_evidence"]["canonical_identity_id"] = str(self.identity["_id"])
        self.direct.client = SimpleNamespace(query=AsyncMock(side_effect=RuntimeError("upstream unavailable")))
        result = await self.lookup()
        self.assertTrue(result["found"])
        self.assertIsNone(result["display_identity_id"])
        self.assertIsNone(result["display_locator"])
        self.assertTrue(result["ranking_identity_evidence"]["read_only"])
        self.assertNotIn("canonical_identity_id", result["ranking_identity_evidence"])
        queue = SimpleNamespace(enqueue_ranking_member=AsyncMock())
        self.assertFalse(await self.service._enqueue_ranking_member_for_sync(
            member=result, repo=queue, batch_id="test-batch", queue_sync_until_time=int(NOW + 1)))
        self.direct.query_now_outcome.assert_not_awaited()
        queue.enqueue_ranking_member.assert_not_awaited()

    async def test_real_local_vote_builds_v2_with_unknown_equipment_without_display_binding(self):
        self.real_local_history()
        # No existing profile is a display binding for this newly verified link.
        self.identities.resolve_ranking_identities_batch.return_value = [None]
        self.identities.resolve_ranking_identities_batch.side_effect = None
        self.direct.client = SimpleNamespace(query=AsyncMock(side_effect=RuntimeError("upstream unavailable")))
        stats = SimpleNamespace(load_publication_baseline=AsyncMock(return_value=None))
        identities = SimpleNamespace(get_equipment_bindings_by_ids=AsyncMock(return_value=[]))
        inspect = SimpleNamespace(list_local_win_candidates_batch=AsyncMock(return_value=[]))
        snapshots = SimpleNamespace(load_local_win_equipment_snapshots=AsyncMock(return_value={}))
        equipment = JjcRankingEquipmentViewService(stats_repo=stats, identity_repo=identities,
            inspect_repo=inspect, snapshot_repo=snapshots, scope=SCOPE, clock=lambda: NOW)
        self.service = replace(self.service, equipment_service=equipment)
        try:
            actual, queue = await self.statistics(self.ranking(), cache=0, equipment=1)
            self.assertNotIn("error", actual)
            view = actual["equipment_view"]
            self.assertEqual(view["schema_version"], 2)
            public = public_equipment_view(view)
            member = public["members"][0]
            self.assertEqual(member["kungfu_freshness"], "local_history")
            self.assertEqual(member["kungfu_history_evidence"]["winning_count"], 3)
            self.assertIsNone(member["local_win_packet"])
            self.assertEqual(member["equipment_status"], "binding_invalid")
            self.assertEqual(public["ranges"]["top_50"]["U"], 1)
            self.assertEqual(actual["kungfu_statistics"]["top_50"]["classification_coverage"], 1)
            identities.get_equipment_bindings_by_ids.assert_not_awaited()
            inspect.list_local_win_candidates_batch.assert_not_awaited()
            snapshots.load_local_win_equipment_snapshots.assert_not_awaited()
            queue.enqueue_ranking_member.assert_not_awaited()
        finally:
            await equipment.close()
