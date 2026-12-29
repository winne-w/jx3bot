"""Ranking authority and query-control boundaries for personal-only history."""
import copy
import asyncio
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from bson import ObjectId

from src.services.jx3.jjc_kungfu_policy import KungfuPolicy, make_scope
from src.services.jx3.jjc_ranking import JjcRankingService

NOW = 2000000000.0
SCOPE = make_scope("test-season", int(NOW - 30 * 86400))


class PersonalRankingIntegrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.member = {"rank": 1, "name": "role-a", "server": "server-a", "zone": "zone-a",
                       "score": 2500, "game_role_id": "123", "role_id": "123",
                       "global_id": None, "found": False, "kungfu": None}
        self.raw = {"rankNum": "1", "score": "2500", "globalId": "SK01-ranking-source",
                    "personId": "account-source", "personInfo": {
                        "roleName": "role-a·server-a", "server": "server-a", "zone": "zone-a",
                        "gameRoleId": "123", "gameGlobalRoleId": "SK01-ranking-source",
                        "person": {"id": "account-source"}}}
        self.personal = SimpleNamespace(resolve=AsyncMock(return_value={"status": "unknown", "reason": "no_wins"}))
        self.policy = KungfuPolicy(SCOPE)
        self.service = JjcRankingService(
            arena_time_tag_url="", arena_ranking_url="", match_detail_url="",
            jjc_ranking_cache_duration=3600, kungfu_cache_duration=3600,
            current_season="test-season", current_season_start="1970-01-01",
            kungfu_healer_list=[], kungfu_dps_list=["冰心诀"],
            kungfu_pinyin_to_chinese={"bingxin": "冰心诀"}, tuilan_request=MagicMock(),
            personal_history_service=self.personal, kungfu_policy=lambda: self.policy,
            kungfu_query_service=SimpleNamespace(cooldown_until=0),
            identity_repo=SimpleNamespace(get_by_id=AsyncMock()))
        self.gate = {"status": "no_kungfu", "reason": "unknown_kungfu"}
        self.old_result = dict(self.member, kungfu_unknown_reason="identity_unresolved")
        self.context = {}
        self.anchor = NOW

    async def lookup(self, *, identity=None, identity_enabled=True, fallback_enabled=True):
        async def old(member, identity, policy, anchor, **kwargs):
            kwargs["round_context"]["personal_history_gate"] = copy.deepcopy(self.gate)
            return copy.deepcopy(self.old_result)
        with patch.object(JjcRankingService, "_query_ranking_member_with_local_fallback", side_effect=old), \
                patch("src.services.jx3.jjc_ranking.time.time", return_value=NOW):
            return await self.service._query_ranking_member_with_personal_fallback(
                copy.deepcopy(self.member), identity, self.policy, self.anchor,
                raw_player=copy.deepcopy(self.raw), ranking_tag=48,
                identity_enabled=identity_enabled, fallback_enabled=fallback_enabled,
                round_context=self.context)

    async def test_live_breaker_preserves_personal_history_but_not_in_cache_only_mode(self):
        from src.services.jx3.jjc_ranking_personal_history import RankingPersonalHistoryService
        from tests.test_jjc_ranking_personal_history import (
            member, raw_row, history_rows, unknown_packet, SCOPE as scope, ANCHOR, NOW as now)

        request = AsyncMock(return_value={"code": 0, "data": history_rows()})
        repo = SimpleNamespace(read_self_weapon=AsyncMock(return_value={
            "status": "unknown", "packet": unknown_packet(), "fingerprint": "b" * 64}))
        evidence = SimpleNamespace(resolve=AsyncMock(return_value={
            "status": "unknown", "reason": "identity_unresolved"}))
        policy = KungfuPolicy(scope)
        service = replace(self.service, kungfu_policy=policy, identity_evidence_service=evidence,
                          personal_history_service=RankingPersonalHistoryService(repo, request, clock=lambda: now))

        async def lookup(rank, cache_only=False):
            return await service._query_ranking_member_with_personal_fallback(
                dict(member(), rank=rank, found=False), None, policy, ANCHOR,
                raw_player=dict(raw_row(), rankNum=rank), ranking_tag=52,
                identity_enabled=True, fallback_enabled=True, round_context=self.context,
                skip_live_query=cache_only)

        with patch("src.services.jx3.jjc_ranking.cfg.JJC_RANKING_UPSTREAM_TIMEOUT_BREAKER", 1), \
                patch("src.services.jx3.jjc_ranking.time.time", return_value=now), \
                patch.object(JjcRankingService, "_query_ranking_live_without_publication",
                             return_value={"status": "upstream_failure", "reason": "request_failed"}) as live:
            await lookup(70)
            self.assertTrue(self.context["upstream_timeout_breaker_open"])
            request.reset_mock()
            self.assertFalse((await lookup(71, cache_only=True))["found"])
            request.assert_not_awaited()
            result = await lookup(227)
            live.assert_awaited_once()
            self.assertFalse(evidence.resolve.call_args.kwargs["allow_remote"])
            self.assertTrue(result["found"], result.get("kungfu_unknown_reason"))
            self.assertEqual("personal_history", result["kungfu_freshness"])
            self.assertEqual("灵素", result["kungfu"])
            self.assertEqual(2, request.await_count)
            service.kungfu_query_service.cooldown_until = now + 60
            self.assertFalse((await lookup(419))["found"])
            self.assertEqual(2, request.await_count)
            live.assert_awaited_once()

    async def test_actual_same_row_sk01_can_reach_personal_service_without_binding(self):
        await self.lookup()
        self.personal.resolve.assert_awaited_once()
        source = self.personal.resolve.call_args.args[1]
        self.assertIn("SK01-ranking-source", str(source))
        self.service.identity_repo.get_by_id.assert_not_awaited()
        self.service.tuilan_request.assert_not_called()

    async def test_existing_valid_result_wins_without_new_requests(self):
        self.old_result.update(found=True, kungfu="冰心诀", kungfu_id=10081, kungfu_freshness="fresh")
        self.assertTrue((await self.lookup())["found"])
        self.personal.resolve.assert_not_awaited()

    async def test_integrity_scope_auth_and_rate_failures_never_start_personal_queries(self):
        for gate in ({"status": "integrity_failure", "reason": "invalid_version"},
                     {"status": "scope_changed", "reason": "scope_mismatch"},
                     {"status": "identity_changed", "reason": "identity_changed"},
                     {"status": "upstream_failure", "auth": True},
                     {"status": "no_kungfu", "rate_limited": True}):
            self.gate = gate
            with self.subTest(gate=gate):
                await self.lookup()
                self.personal.resolve.assert_not_awaited()

    async def test_stale_indicator_locator_mismatch_is_separate_from_raw_sk01(self):
        self.gate = {"status": "identity_changed", "reason": "indicator_locator_mismatch"}
        await self.lookup()
        self.personal.resolve.assert_awaited_once()

    async def test_original_numeric_identity_cannot_be_replaced(self):
        self.member["global_id"] = "456"
        self.raw["personInfo"]["globalId"] = "456"
        await self.lookup()
        self.personal.resolve.assert_not_awaited()

    async def test_profile_numeric_id_does_not_revoke_independent_original_source(self):
        self.member.update(global_id="456", display_identity_id="profile-only")
        self.old_result.update(global_id="456", display_identity_id="profile-only")
        await self.lookup()
        self.personal.resolve.assert_awaited_once()
        original = self.personal.resolve.call_args.args[0]
        self.assertNotIn("global_id", original)
        self.assertNotIn("display_identity_id", original)
        self.assertEqual(original["name"], self.member["name"])

    async def test_real_personal_history_handles_missing_raw_id_and_borrowed_profile_id(self):
        from tests.test_jjc_ranking_personal_accountless import accountless_row
        from tests.test_jjc_ranking_personal_history import (
            member, history_rows, SCOPE as PERSONAL_SCOPE, ANCHOR, NOW as PERSONAL_NOW)
        from src.services.jx3.jjc_ranking_personal_history import RankingPersonalHistoryService
        self.member, self.raw = member(), accountless_row()
        self.member.update(game_role_id="", role_id="999", global_id="456")
        self.raw["personInfo"]["gameRoleId"] = ""
        self.anchor, self.policy = ANCHOR, KungfuPolicy(PERSONAL_SCOPE)
        self.old_result = dict(self.member, found=False, kungfu=None, kungfu_unknown_reason="identity_unresolved")
        request = AsyncMock(return_value={"code": 0, "data": history_rows()})
        weapon = SimpleNamespace(read_self_weapon=AsyncMock(side_effect=AssertionError("no weapon read")))
        personal = RankingPersonalHistoryService(weapon, request, clock=lambda: PERSONAL_NOW)
        self.service = replace(self.service, personal_history_service=personal)
        result = await self.lookup()
        self.assertTrue(result["found"])
        self.assertEqual(result["kungfu"], "灵素")
        self.assertIsNone(result["game_role_id"])
        self.assertNotIn("global_id", result)
        self.assertEqual(request.await_count, 2)
        weapon.read_self_weapon.assert_not_awaited()

    async def test_final_local_conflicts_and_incomplete_scans_stop_independent_queries(self):
        for reason in ("identity_ambiguous", "identity_conflict", "evidence_conflict",
                       "candidate_scan_incomplete", "identity_evidence_timeout",
                       "identity_evidence_read_failed", "local_history_read_failed", None):
            with self.subTest(reason=reason):
                self.old_result["kungfu_unknown_reason"] = reason
                await self.lookup()
                self.personal.resolve.assert_not_awaited()

    async def test_profile_id_is_not_removed_after_non_whitelisted_local_failure(self):
        self.member["global_id"] = "456"
        self.old_result.update(global_id="456", kungfu_unknown_reason="invalid_indicator")
        await self.lookup()
        self.personal.resolve.assert_not_awaited()

    async def test_cooldown_and_round_stop_prevent_more_http(self):
        self.service.kungfu_query_service.cooldown_until = NOW + 1
        await self.lookup()
        self.personal.resolve.assert_not_awaited()
        self.service.kungfu_query_service.cooldown_until = 0
        self.context["personal_history_stopped"] = True
        await self.lookup()
        self.personal.resolve.assert_not_awaited()

    async def test_disabling_either_feature_preserves_old_behavior(self):
        await self.lookup(identity_enabled=False)
        await self.lookup(fallback_enabled=False)
        self.personal.resolve.assert_not_awaited()

    async def test_conflicting_raw_sk01_does_not_start_query(self):
        self.raw["globalId"] = "SK01-different-source"
        await self.lookup()
        self.personal.resolve.assert_not_awaited()

    async def test_personal_result_never_authorizes_immediate_or_saved_queue_write(self):
        member = dict(self.member, kungfu_freshness="personal_history",
                      ranking_personal_history_evidence={"version": 1})
        self.assertFalse(self.service._should_enqueue_ranking_member_immediately(
            member=member, rank=1, total_players=1000))
        repo = SimpleNamespace(enqueue_ranking_member=AsyncMock())
        self.assertFalse(await self.service._enqueue_ranking_member_for_sync(
            member=member, repo=repo, batch_id="batch", queue_sync_until_time=int(NOW)))
        repo.enqueue_ranking_member.assert_not_awaited()

    async def test_complete_personal_result_keeps_packet_without_current_authority(self):
        from tests.test_jjc_ranking_personal_history import (
            make_personal_member, member, raw_row, SCOPE as PERSONAL_SCOPE, ANCHOR)
        self.member, self.raw = member(), raw_row()
        self.anchor, self.policy = ANCHOR, KungfuPolicy(PERSONAL_SCOPE)
        self.old_result = dict(self.member, found=False, kungfu=None, kungfu_unknown_reason="identity_unresolved")
        self.personal.resolve.return_value = dict(make_personal_member(), status="ok")
        result = await self.lookup()
        self.assertTrue(result["found"])
        self.assertEqual(result["kungfu_freshness"], "personal_history")
        self.assertEqual(result["local_win_packet"]["source"], "personal_history_v1")
        self.assertIs(result["local_win_packet"]["team_ready"], False)
        self.assertEqual(result["local_win_packet"]["teammates"], [])
        self.assertNotIn("global_id", result)
        self.assertNotIn("display_identity_id", result)

    async def test_changed_source_or_anchor_result_is_not_published(self):
        from tests.test_jjc_ranking_personal_history import (
            make_personal_member, member, raw_row, SCOPE as PERSONAL_SCOPE, ANCHOR)
        self.member, self.raw = member(), raw_row()
        self.anchor, self.policy = ANCHOR + 1, KungfuPolicy(PERSONAL_SCOPE)
        self.old_result = dict(self.member, found=False, kungfu=None, kungfu_unknown_reason="identity_unresolved")
        self.personal.resolve.return_value = dict(make_personal_member(), status="ok")
        self.assertFalse((await self.lookup())["found"])

    def bound_personal_fixture(self):
        from tests.test_jjc_ranking_personal_history import (
            make_personal_member, member, raw_row, SCOPE as PERSONAL_SCOPE, ANCHOR)
        self.member, self.raw = member(), raw_row()
        self.anchor, self.policy = ANCHOR, KungfuPolicy(PERSONAL_SCOPE)
        self.old_result = dict(self.member, found=False, kungfu=None, kungfu_unknown_reason="identity_unresolved")
        expected = dict(make_personal_member(), status="ok")
        observed = datetime(2030, 1, 1, tzinfo=timezone.utc)
        current = {"_id": ObjectId(), "identity_key": "game:fixture-zone:101",
                   "server": self.member["server"], "name": self.member["name"],
                   "zone": self.member["zone"], "game_role_id": self.member["game_role_id"],
                   "role_id": self.member["game_role_id"], "global_id": None,
                   "role_info_source": "indicator", "global_role_id_refresh_source": "indicator_replay_verified",
                   "global_role_id_refreshed_at": observed}
        self.service.identity_repo.get_by_id.side_effect = lambda _: copy.deepcopy(current)
        return expected, current, observed

    async def test_observation_updates_during_personal_resolve_keep_original_self_packet(self):
        expected, current, observed = self.bound_personal_fixture()
        entered, release = asyncio.Event(), asyncio.Event()
        async def blocked(*args, **kwargs):
            entered.set()
            await release.wait()
            return copy.deepcopy(expected)
        self.personal.resolve.side_effect = blocked
        pending = asyncio.create_task(self.lookup(identity=copy.deepcopy(current)))
        try:
            await asyncio.wait_for(entered.wait(), 2)
            current.update(updated_at=observed + timedelta(seconds=1), profile_observed_at=NOW,
                role_info_updated_at=NOW, role_info_observed_match_time=int(NOW),
                global_role_id_refreshed_at=observed + timedelta(seconds=1))
        finally:
            release.set()
        result = await asyncio.wait_for(pending, 2)
        self.assertEqual(result, expected)
        self.assertTrue(result["found"])
        self.assertEqual(result["kungfu_freshness"], "personal_history")
        self.assertEqual(result["local_win_packet"], expected["local_win_packet"])
        self.assertEqual(result["local_win_packet"]["teammates"], [])
        self.assertFalse(result["local_win_packet"]["team_ready"])
        self.assertNotIn("global_id", result)
        self.assertNotIn("display_identity_id", result)
        self.personal.resolve.assert_awaited_once()
        self.assertEqual(self.personal.resolve.call_args.args[3], self.anchor)

    async def test_identity_read_error_after_personal_resolve_is_not_identity_changed(self):
        expected, current, _ = self.bound_personal_fixture()
        entered, release = asyncio.Event(), asyncio.Event()
        async def blocked(*args, **kwargs):
            entered.set()
            await release.wait()
            return copy.deepcopy(expected)
        self.personal.resolve.side_effect = blocked
        pending = asyncio.create_task(self.lookup(identity=copy.deepcopy(current)))
        try:
            await asyncio.wait_for(entered.wait(), 2)
            self.service.identity_repo.get_by_id.side_effect = OSError("fixture identity read unavailable")
        finally:
            release.set()
        result = await asyncio.wait_for(pending, 2)
        self.assertFalse(result["found"])
        self.assertEqual(result["kungfu_unknown_reason"], "identity_read_failed")
        self.assertNotEqual(result["kungfu_unknown_reason"], "identity_changed")
        self.assertNotIn("local_win_packet", result)
        self.personal.resolve.assert_awaited_once()
        self.service.tuilan_request.assert_not_called()

    async def test_round_stop_reaches_existing_query_cooldown_before_next_role(self):
        self.context["personal_history_stopped"] = True
        async def old(*args, **kwargs):
            self.assertGreaterEqual(self.service.kungfu_query_service.cooldown_until, NOW + 300)
            return copy.deepcopy(self.old_result)
        with patch.object(JjcRankingService, "_query_ranking_member_with_local_fallback", side_effect=old), \
                patch("src.services.jx3.jjc_ranking.time.time", return_value=NOW):
            await self.service._query_ranking_member_with_personal_fallback(
                self.member, None, self.policy, NOW, raw_player=self.raw, ranking_tag=48,
                identity_enabled=True, fallback_enabled=True, round_context=self.context)
        self.personal.resolve.assert_not_awaited()

    def test_personal_retry_after_deadline_is_preserved_across_clients(self):
        self.service._apply_personal_history_cooldown({"personal_history_stopped": True,
            "personal_history_cooldown_until": NOW + 400})
        self.assertEqual(NOW + 400, self.service.kungfu_query_service.cooldown_until)

    async def test_late_timeout_rate_limit_blocks_old_realtime_path_in_new_round(self):
        from src.services.jx3.jjc_ranking_personal_history import RankingPersonalHistoryService
        from tests.test_jjc_ranking_personal_history import (
            FakeRepo, member, raw_row, SCOPE as scope, ANCHOR)
        finish = asyncio.Event()
        async def response(*args):
            await finish.wait()
            return {"code": 429, "retry_after": 400}
        personal = RankingPersonalHistoryService(FakeRepo(), AsyncMock(side_effect=response),
            clock=lambda: NOW, deadline_seconds=.5)
        self.service = replace(self.service, personal_history_service=personal)
        self.member, self.raw, self.anchor, self.policy = member(), raw_row(), ANCHOR, KungfuPolicy(scope)
        self.old_result = dict(self.member, found=False, kungfu=None, kungfu_unknown_reason="identity_unresolved")
        first = await self.lookup()
        self.assertEqual(1, personal.request.await_count, first)
        self.assertFalse(self.context.get("personal_history_stopped", False))
        finish.set()
        await asyncio.gather(*list(personal._owners))
        self.assertEqual(NOW + 400, personal.cooldown_until)
        self.context = {}
        client = SimpleNamespace(query=AsyncMock())
        self.service.kungfu_query_service.client = client
        with patch("src.services.jx3.jjc_ranking.time.time", return_value=NOW + 301):
            await self.service._query_ranking_member_with_personal_fallback(
                self.member, None, self.policy, self.anchor, raw_player=self.raw, ranking_tag=48,
                identity_enabled=True, fallback_enabled=True, round_context=self.context)
        client.query.assert_not_awaited()
        self.assertEqual(NOW + 400, self.service.kungfu_query_service.cooldown_until)

    async def personal_statistics(self, equipment_enabled=1, *, identity_evidence_service=None):
        from src.services.jx3.jjc_ranking_personal_history import RankingPersonalHistoryService
        from src.services.jx3.jjc_ranking_equipment_view import JjcRankingEquipmentViewService
        from src.services.jx3.jjc_ranking_equipment import public_equipment_view
        from src.utils.jjc_equipment_schema import validate_equipment_view
        from tests.test_jjc_ranking_personal_history import (
            member, raw_row, history_rows, unknown_packet, SCOPE as scope, ANCHOR, NOW as now)
        from tests.test_jjc_ranking_equipment_view import FakeIdentities, FakeInspect, FakeSnapshots, FakeStats
        async def read_weapon(provenance, latest, requested_scope, anchor):
            packet = unknown_packet(latest)
            packet.update(equipment_state="purple", weapon_name="本人测试紫武", weapon_quality=4,
                          weapon_icon="https://example.invalid/self.png", missing_reasons={})
            return {"status": "ok", "packet": packet, "fingerprint": "b" * 64}
        request = AsyncMock(return_value={"code": 0, "data": history_rows()})
        personal = RankingPersonalHistoryService(SimpleNamespace(read_self_weapon=read_weapon), request, clock=lambda: now)
        identities, inspect, snapshots, stats = FakeIdentities([]), FakeInspect(), FakeSnapshots(), FakeStats()
        equipment = JjcRankingEquipmentViewService(stats_repo=stats, identity_repo=identities,
            inspect_repo=inspect, snapshot_repo=snapshots, scope=scope, clock=lambda: now)
        self.addAsyncCleanup(equipment.close)
        service = replace(self.service, personal_history_service=personal, equipment_service=equipment,
            identity_evidence_service=identity_evidence_service,
            kungfu_policy=KungfuPolicy(scope), kungfu_healer_list=["灵素"], kungfu_dps_list=[])
        unresolved = dict(member(), found=False, kungfu=None, kungfu_freshness="unknown", kungfu_unknown_reason="identity_unresolved")
        resolved = {"members": [unresolved], "identities": [None], "refresh_degraded": False,
                    "kungfu_cache_scope": scope}
        async def old(*args, **kwargs):
            kwargs["round_context"]["personal_history_gate"] = {"status": "no_kungfu"}
            return copy.deepcopy(unresolved)
        flags = {"JJC_RANKING_KUNGFU_CACHE_ENABLED": 1, "JJC_KUNGFU_REFRESH_ENABLED": 0,
                 "JJC_RANKING_VERIFIED_IDENTITY_ENABLED": 1,
                 "JJC_RANKING_LOCAL_KUNGFU_FALLBACK_ENABLED": 1,
                 "JJC_RANKING_LOCAL_WIN_EQUIPMENT_ENABLED": equipment_enabled}
        queue = SimpleNamespace(enqueue_ranking_member=AsyncMock())
        with ExitStack() as stack:
            for key, value in flags.items():
                stack.enter_context(patch("src.services.jx3.jjc_ranking.cfg." + key, value))
            stack.enter_context(patch("src.services.jx3.jjc_ranking.time.time", return_value=now))
            stack.enter_context(patch("src.services.jx3.jjc_ranking.logger", MagicMock()))
            stack.enter_context(patch("src.services.jx3.jjc_ranking.JjcSyncRepo", return_value=queue))
            stack.enter_context(patch.object(JjcRankingService, "resolve_ranking_kungfus", new=AsyncMock(return_value=resolved)))
            stack.enter_context(patch.object(JjcRankingService, "_query_ranking_member_with_local_fallback", side_effect=old))
            raw = raw_row()
            raw["personInfo"]["globalRoleId"] = "SK01-legacy-locator-must-not-be-restored"
            actual = await service.get_ranking_kungfu_data({"cache_time": ANCHOR, "defaultWeek": 48, "data": [raw]})
        self.assertNotIn("error", actual)
        return actual, service, equipment, queue, request, identities, inspect, snapshots

    async def test_full_statistics_freezes_real_personal_source_and_self_weapon_without_authority(self):
        from src.services.jx3.jjc_ranking_equipment import public_equipment_view
        from src.utils.jjc_equipment_schema import validate_equipment_view
        actual, _, _, queue, request, identities, inspect, snapshots = await self.personal_statistics()
        frozen = actual["equipment_view"]
        validate_equipment_view(frozen)
        row = frozen["members"][0]
        self.assertEqual("personal_history", row["kungfu_freshness"])
        self.assertEqual("灵素", row["kungfu"])
        self.assertEqual("本人测试紫武", row["local_win_packet"]["weapon_name"])
        self.assertEqual([], row["local_win_packet"]["teammates"])
        self.assertFalse(row["local_win_packet"]["team_ready"])
        self.assertIsNone(row.get("global_id"))
        self.assertIsNone(row.get("display_identity_id"))
        public_row = public_equipment_view(frozen)["members"][0]
        self.assertNotIn("ranking_personal_history_evidence", public_row)
        for value in actual["kungfu_statistics"].values():
            self.assertEqual(1, value["kungfu_cache"]["personal_history"])
            self.assertEqual(0, value["kungfu_cache"]["coverage"])
            self.assertEqual(1, value["classification_coverage"])
            self.assertEqual(1, value["equipment_metrics"]["P"])
        self.assertEqual(2, request.await_count)
        queue.enqueue_ranking_member.assert_not_awaited()
        self.assertEqual([], identities.calls)
        self.assertEqual([], inspect.calls)
        self.assertEqual([], snapshots.calls)

    async def test_v1_personal_writer_preserves_weapon_and_can_later_build_frozen_view(self):
        from src.storage.mongo_repos.jjc_ranking_stats_repo import JjcRankingStatsRepo
        from src.utils.jjc_equipment_schema import validate_equipment_view
        from tests.test_jjc_ranking_personal_history import SCOPE as scope, ANCHOR
        actual, service, equipment, queue, request, identities, inspect, snapshots = await self.personal_statistics(0)
        self.assertNotIn("equipment_view", actual)
        summary = service._build_summary_payload(actual)
        details = service._build_detail_payloads(actual["kungfu_statistics"])
        doc = next(d for d in details if d["range"] == "top_50" and d["lane"] == "healer")
        row = doc["members"][0]
        self.assertIs(row["found"], True)
        self.assertEqual("灵素", row["kungfu"])
        self.assertEqual("本人测试紫武", row["weapon_name"])
        self.assertEqual(4, row["weapon_quality"])
        summary.update(timestamp=ANCHOR, schema_version=1, current_season=scope["season_id"],
                       ranking_display_kind="current", kungfu_cache_scope=scope)
        cursor = MagicMock()
        cursor.max_time_ms.return_value = cursor
        cursor.to_list = AsyncMock(return_value=[doc])
        db = SimpleNamespace(jjc_ranking_stat_summaries=SimpleNamespace(find_one=AsyncMock(return_value=summary)),
            jjc_ranking_stat_details=SimpleNamespace(find=MagicMock(return_value=cursor)))
        context = await JjcRankingStatsRepo(db=db).load_frozen_equipment_context(ANCHOR)
        self.assertTrue(context["complete"])
        frozen = await equipment.build_frozen_view(timestamp=ANCHOR, members=context["members"])
        validate_equipment_view(frozen)
        self.assertEqual("purple", frozen["members"][0]["local_win_packet"]["equipment_state"])
        self.assertEqual([], frozen["members"][0]["local_win_packet"]["teammates"])
        queue.enqueue_ranking_member.assert_not_awaited()

    async def test_full_statistics_skips_identity_evidence_enrichment_for_personal_history_members(self):
        from src.utils.jjc_equipment_schema import validate_equipment_view
        identity_evidence = SimpleNamespace(resolve=AsyncMock(return_value={
            "status": "verified",
            "global_id": "999888777",
            "ranking_identity_evidence": {
                "source": "match_detail_projection",
                "match_id": 12345,
                "canonical_identity_id": "should-not-attach",
            },
        }))
        actual, _, _, queue, _, identities, inspect, snapshots = await self.personal_statistics(
            equipment_enabled=1,
            identity_evidence_service=identity_evidence,
        )
        frozen = actual["equipment_view"]
        validate_equipment_view(frozen)
        row = frozen["members"][0]
        self.assertEqual("personal_history", row["kungfu_freshness"])
        self.assertIsNone(row.get("global_id"))
        self.assertNotIn("ranking_identity_evidence", row)
        identity_evidence.resolve.assert_not_awaited()
        queue.enqueue_ranking_member.assert_not_awaited()
        self.assertEqual([], identities.calls)
        self.assertEqual([], inspect.calls)
        self.assertEqual([], snapshots.calls)

    async def test_full_statistics_still_enriches_non_personal_found_members_without_global_id(self):
        from src.services.jx3.jjc_ranking_equipment_view import JjcRankingEquipmentViewService
        from tests.test_jjc_ranking_personal_history import (
            member, raw_row, SCOPE as scope, ANCHOR, NOW as now)
        from tests.test_jjc_ranking_equipment_view import FakeIdentities, FakeInspect, FakeSnapshots, FakeStats
        identity_evidence = SimpleNamespace(resolve=AsyncMock(return_value={
            "status": "verified",
            "global_id": "999888777",
            "ranking_identity_evidence": {
                "source": "match_detail_projection",
                "match_id": 12345,
                "canonical_identity_id": "strip-me",
            },
        }))
        identities, inspect, snapshots, stats = FakeIdentities([]), FakeInspect(), FakeSnapshots(), FakeStats()
        equipment = JjcRankingEquipmentViewService(stats_repo=stats, identity_repo=identities,
            inspect_repo=inspect, snapshot_repo=snapshots, scope=scope, clock=lambda: now)
        self.addAsyncCleanup(equipment.close)
        service = replace(self.service, equipment_service=equipment,
            identity_evidence_service=identity_evidence,
            kungfu_policy=KungfuPolicy(scope), kungfu_healer_list=["灵素"], kungfu_dps_list=[])
        cached = dict(member(), found=True, kungfu="灵素", kungfu_id=10627,
                      kungfu_freshness="fresh", kungfu_source="role_indicator", global_id=None)
        resolved = {"members": [cached], "identities": [None], "refresh_degraded": False,
                    "kungfu_cache_scope": scope}
        flags = {"JJC_RANKING_KUNGFU_CACHE_ENABLED": 1, "JJC_KUNGFU_REFRESH_ENABLED": 0,
                 "JJC_RANKING_VERIFIED_IDENTITY_ENABLED": 1,
                 "JJC_RANKING_LOCAL_KUNGFU_FALLBACK_ENABLED": 1,
                 "JJC_RANKING_LOCAL_WIN_EQUIPMENT_ENABLED": 1}
        queue = SimpleNamespace(enqueue_ranking_member=AsyncMock())
        with ExitStack() as stack:
            for key, value in flags.items():
                stack.enter_context(patch("src.services.jx3.jjc_ranking.cfg." + key, value))
            stack.enter_context(patch("src.services.jx3.jjc_ranking.time.time", return_value=now))
            stack.enter_context(patch("src.services.jx3.jjc_ranking.logger", MagicMock()))
            stack.enter_context(patch("src.services.jx3.jjc_ranking.JjcSyncRepo", return_value=queue))
            stack.enter_context(patch.object(JjcRankingService, "resolve_ranking_kungfus", new=AsyncMock(return_value=resolved)))
            actual = await service.get_ranking_kungfu_data({"cache_time": ANCHOR, "defaultWeek": 48, "data": [raw_row()]})
        self.assertNotIn("error", actual)
        identity_evidence.resolve.assert_awaited_once()
        row = actual["equipment_view"]["members"][0]
        self.assertEqual("999888777", row["global_id"])
        self.assertTrue(row["ranking_identity_evidence"]["read_only"])
        self.assertTrue(row["ranking_identity_evidence"]["classification_only"])
        self.assertNotIn("canonical_identity_id", row["ranking_identity_evidence"])
