from __future__ import annotations

import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

import src.infra.http_client as http_client_mod
from src.infra.http_client import HttpClient
from src.infra.qq_compat import safe_bot_send
from src.plugins.jx3bot_handlers.jjc_ranking import register as register_jjc_ranking
from src.services.jx3.jjc_kungfu_policy import KungfuPolicy, make_scope
from src.services.jx3.jjc_ranking import JjcRankingService


class TestSharedAsyncClientSelfHealing(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await http_client_mod.close_shared_async_clients()

    async def asyncTearDown(self):
        await http_client_mod.close_shared_async_clients()

    async def test_consecutive_timeouts_reset_shared_async_client(self):
        created_clients = []

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                self.is_closed = False
                self.calls = 0
                created_clients.append(self)

            async def request(self, *args, **kwargs):
                self.calls += 1
                if self is created_clients[0]:
                    raise httpx.ReadTimeout("simulated stuck pool")
                resp = MagicMock()
                resp.status_code = 200
                resp.json.return_value = {"code": 0, "ok": True}
                return resp

            async def aclose(self):
                self.is_closed = True

        with patch.object(http_client_mod, "_REAL_ASYNC_CLIENT", FakeAsyncClient), patch.object(
            http_client_mod.httpx, "AsyncClient", FakeAsyncClient
        ):
            client = HttpClient(timeout=5.0, retries=0, verify=False)
            for _ in range(http_client_mod._SHARED_ASYNC_CLIENT_RESET_THRESHOLD):
                res = await client.arequest_json("POST", "https://m.pvp.xoyo.com/role/indicator")
                self.assertEqual(res.get("error"), "request_failed")

            await asyncio.sleep(0)
            self.assertTrue(created_clients[0].is_closed)

            ok = await client.arequest_json("POST", "https://m.pvp.xoyo.com/role/indicator")
            self.assertEqual(ok, {"code": 0, "ok": True})
            self.assertEqual(len(created_clients), 2)
            self.assertEqual(http_client_mod._SHARED_ASYNC_CLIENT_FAILURES.get(False), 0)

    async def test_cancelled_errors_also_trigger_pool_reset(self):
        created_clients = []

        class CancellingAsyncClient:
            def __init__(self, *args, **kwargs):
                self.is_closed = False
                created_clients.append(self)

            async def request(self, *args, **kwargs):
                raise asyncio.CancelledError()

            async def aclose(self):
                self.is_closed = True

        with patch.object(http_client_mod, "_REAL_ASYNC_CLIENT", CancellingAsyncClient), patch.object(
            http_client_mod.httpx, "AsyncClient", CancellingAsyncClient
        ):
            client = HttpClient(timeout=5.0, retries=0, verify=False)
            for _ in range(http_client_mod._SHARED_ASYNC_CLIENT_RESET_THRESHOLD):
                with self.assertRaises(asyncio.CancelledError):
                    await client.arequest_json("POST", "https://m.pvp.xoyo.com/role/indicator")

            await asyncio.sleep(0)
            self.assertEqual(len(created_clients), 1)
            self.assertTrue(created_clients[0].is_closed)


class TestRankingTimeoutBreaker(unittest.IsolatedAsyncioTestCase):
    async def test_breaker_opens_after_consecutive_timeouts_and_skips_live_queries(self):
        policy = KungfuPolicy(make_scope("苍生铸世", 1762099200))
        identity = {
            "_id": "id1",
            "server": "唯我独尊",
            "name": "测试角色",
            "zone": "电信区",
            "game_role_id": "10001",
            "role_id": "10001",
        }
        member = {
            "rank": 1,
            "server": "唯我独尊",
            "name": "测试角色",
            "zone": "电信区",
            "game_role_id": "10001",
            "role_id": "10001",
            "found": False,
        }

        identity_repo = MagicMock()
        identity_repo.get_by_id = AsyncMock(return_value=dict(identity))

        kungfu_query_service = MagicMock()
        kungfu_query_service.cooldown_until = 0
        kungfu_query_service.query_now_outcome = AsyncMock(
            return_value={"status": "upstream_failure", "reason": "request_timeout"}
        )

        identity_evidence_service = MagicMock()
        identity_evidence_service.resolve = AsyncMock(
            return_value={
                "status": "verified",
                "global_id": "999001",
                "canonical_identity_id": "id1",
                "ranking_identity_evidence": {"source": "local_history"},
            }
        )

        local_kungfu_service = MagicMock()
        local_kungfu_service.resolve = AsyncMock(
            return_value={"found": True, "kungfu": "离经易道", "kungfu_freshness": "local_history"}
        )

        service = JjcRankingService(
            arena_time_tag_url="",
            arena_ranking_url="",
            match_detail_url="",
            jjc_ranking_cache_duration=60,
            kungfu_cache_duration=60,
            current_season="苍生铸世",
            current_season_start="2026-11-02",
            kungfu_healer_list=["离经易道"],
            kungfu_dps_list=["紫霞功"],
            kungfu_pinyin_to_chinese={},
            tuilan_request=lambda *a, **k: {},
            identity_repo=identity_repo,
            kungfu_query_service=kungfu_query_service,
            identity_evidence_service=identity_evidence_service,
            local_kungfu_service=local_kungfu_service,
            kungfu_policy=policy,
        )

        import config as cfg

        round_context = {}
        with patch.object(cfg, "JJC_RANKING_UPSTREAM_TIMEOUT_BREAKER", 5, create=True):
            for rank in range(1, 8):
                item = dict(member, rank=rank)
                res = await service._query_ranking_member_with_local_fallback(
                    item,
                    identity,
                    policy,
                    anchor=1796583610.0,
                    identity_enabled=True,
                    fallback_enabled=True,
                    round_context=round_context,
                    allow_cache_reuse=True,
                )
                self.assertTrue(res["found"])
                self.assertEqual(res["kungfu"], "离经易道")

        self.assertTrue(round_context.get("upstream_timeout_breaker_open"))
        # Configured breaker threshold is 5: ranks 6 and 7 must skip query_now_outcome.
        self.assertEqual(kungfu_query_service.query_now_outcome.await_count, 5)

    async def test_use_cached_kungfu_skips_live_query_and_uses_local_history_in_new_mode(self):
        policy = KungfuPolicy(make_scope("苍生铸世", 1762099200))
        identity = {
            "_id": "id_cache_only",
            "server": "唯我独尊",
            "name": "测试角色",
            "zone": "电信区",
            "game_role_id": "10002",
            "role_id": "10002",
        }
        member = {
            "rank": 1,
            "server": "唯我独尊",
            "name": "测试角色",
            "zone": "电信区",
            "game_role_id": "10002",
            "role_id": "10002",
            "found": False,
        }

        identity_repo = MagicMock()
        identity_repo.get_by_id = AsyncMock(return_value=dict(identity))

        kungfu_query_service = MagicMock()
        kungfu_query_service.cooldown_until = 0
        kungfu_query_service.query_now_outcome = AsyncMock()

        identity_evidence_service = MagicMock()
        identity_evidence_service.resolve = AsyncMock(
            return_value={
                "status": "verified",
                "global_id": "999002",
                "canonical_identity_id": "id_cache_only",
                "ranking_identity_evidence": {"source": "local_history"},
            }
        )

        local_kungfu_service = MagicMock()
        local_kungfu_service.resolve = AsyncMock(
            return_value={"found": True, "kungfu": "紫霞功", "kungfu_freshness": "local_history"}
        )

        service = JjcRankingService(
            arena_time_tag_url="",
            arena_ranking_url="",
            match_detail_url="",
            jjc_ranking_cache_duration=60,
            kungfu_cache_duration=60,
            current_season="苍生铸世",
            current_season_start="2026-11-02",
            kungfu_healer_list=["离经易道"],
            kungfu_dps_list=["紫霞功"],
            kungfu_pinyin_to_chinese={},
            tuilan_request=lambda *a, **k: {},
            identity_repo=identity_repo,
            kungfu_query_service=kungfu_query_service,
            identity_evidence_service=identity_evidence_service,
            local_kungfu_service=local_kungfu_service,
            kungfu_policy=policy,
        )

        res = await service._query_ranking_member_with_personal_fallback(
            member,
            identity,
            policy,
            anchor=1796583610.0,
            raw_player={"personInfo": {"roleName": "测试角色", "server": "唯我独尊", "gameRoleId": "10002"}},
            ranking_tag=49,
            identity_enabled=True,
            fallback_enabled=True,
            round_context={},
            allow_cache_reuse=True,
            skip_live_query=True,
        )

        self.assertTrue(res["found"])
        self.assertEqual(res["kungfu"], "紫霞功")
        self.assertEqual(res["kungfu_freshness"], "local_history")
        self.assertEqual(kungfu_query_service.query_now_outcome.await_count, 0)
        identity_evidence_service.resolve.assert_awaited_once()
        _, kwargs = identity_evidence_service.resolve.call_args
        self.assertFalse(kwargs["allow_remote"])


class TestExpiredCacheReusePolicy(unittest.IsolatedAsyncioTestCase):
    def test_allow_expired_stale_uses_expired_same_season_cache_and_rejects_other_seasons(self):
        scope = make_scope("苍生铸世", 1762099200)
        strict_policy = KungfuPolicy(scope, refresh_seconds=21600, max_stale_seconds=86400)
        relaxed_policy = KungfuPolicy(
            scope, refresh_seconds=21600, max_stale_seconds=86400, allow_expired_stale=True
        )
        now = 1796600000.0
        # 48 hours old (> 24h max_stale_seconds)
        expired_same_season = {
            **scope,
            "publish_version": 1,
            "name": "离经易道",
            "kungfu_id": 10028,
            "requested_at": now - 172805,
            "verified_at": now - 172800,
        }
        self.assertEqual(
            strict_policy.evaluate(expired_same_season, now, valid_names={"离经易道"}),
            {"freshness": "unknown", "reason": "expired"},
        )
        self.assertEqual(
            relaxed_policy.evaluate(expired_same_season, now, valid_names={"离经易道"}),
            {"freshness": "stale", "reason": None},
        )

        # Missing or wrong season must still be unknown -> forces sync fetch
        self.assertEqual(
            relaxed_policy.evaluate(None, now, valid_names={"离经易道"}),
            {"freshness": "unknown", "reason": "missing"},
        )
        wrong_season = {**expired_same_season, "season_id": "旧赛季"}
        self.assertEqual(
            relaxed_policy.evaluate(wrong_season, now, valid_names={"离经易道"}),
            {"freshness": "unknown", "reason": "scope_mismatch"},
        )

    async def test_resolve_ranking_kungfus_uses_expired_cache_and_registers_for_async_refresh(self):
        import config as cfg
        from src.services.jx3.jjc_kungfu_meta import get_jjc_kungfu_catalog

        canonical_id = {item["name"]: item["id"] for item in get_jjc_kungfu_catalog()}["离经易道"]
        scope = make_scope("苍生铸世", 1762099200)
        policy = KungfuPolicy(
            scope, refresh_seconds=21600, max_stale_seconds=86400, allow_expired_stale=True
        )
        now = 1796600000.0
        expired_identity = {
            "_id": "id_expired",
            "server": "唯我独尊",
            "name": "过期缓存角色",
            "zone": "电信区",
            "game_role_id": "20001",
            "role_id": "20001",
            "global_id": "888001",
            "jjc_kungfu": {
                **scope,
                "publish_version": 1,
                "name": "离经易道",
                "kungfu_id": canonical_id,
                "source": "indicator",
                "requested_at": now - 200005,
                "verified_at": now - 200000,
            },
        }
        missing_identity = {
            "_id": "id_missing",
            "server": "唯我独尊",
            "name": "无缓存角色",
            "zone": "电信区",
            "game_role_id": "20002",
            "role_id": "20002",
            "global_id": "888002",
        }
        identity_repo = MagicMock()
        identity_repo.resolve_ranking_identities_batch = AsyncMock(
            return_value=[expired_identity, missing_identity]
        )
        refresh_repo = MagicMock()
        refresh_repo.register = AsyncMock()

        service = JjcRankingService(
            arena_time_tag_url="",
            arena_ranking_url="",
            match_detail_url="",
            jjc_ranking_cache_duration=60,
            kungfu_cache_duration=60,
            current_season="苍生铸世",
            current_season_start="2026-11-02",
            kungfu_healer_list=["离经易道"],
            kungfu_dps_list=["紫霞功"],
            kungfu_pinyin_to_chinese={},
            tuilan_request=lambda *a, **k: {},
            identity_repo=identity_repo,
            kungfu_refresh_repo=refresh_repo,
            kungfu_policy=policy,
        )

        ranking_data = {
            "data": [
                {"personInfo": {"server": "唯我独尊", "roleName": "过期缓存角色", "zone": "电信区", "gameRoleId": "20001", "globalId": "888001"}},
                {"personInfo": {"server": "唯我独尊", "roleName": "无缓存角色", "zone": "电信区", "gameRoleId": "20002", "globalId": "888002"}},
            ]
        }
        with patch.object(cfg, "JJC_KUNGFU_REFRESH_ENABLED", 1), patch.object(
            cfg, "JJC_RANKING_KUNGFU_CACHE_ENABLED", 1
        ):
            resolved = await service.resolve_ranking_kungfus(ranking_data, policy=policy, preserve_ranking_ids=True)

        self.assertTrue(resolved["members"][0]["found"])
        self.assertEqual(resolved["members"][0]["kungfu"], "离经易道")
        self.assertEqual(resolved["members"][0]["kungfu_freshness"], "stale")
        self.assertFalse(resolved["members"][1]["found"])
        refresh_repo.register.assert_awaited_once()
        registered_identities = refresh_repo.register.call_args.args[0]
        self.assertEqual([item["_id"] for item in registered_identities], ["id_expired"])


class TestRankingSingleFlightGuard(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_same_tag_rejected_and_released_after_completion(self):
        handlers = []

        class FakeMatcher:
            def handle(self):
                def decorator(fn):
                    handlers.append(fn)
                    return fn

                return decorator

        gate = asyncio.Event()
        started = asyncio.Event()
        sent_messages = []

        async def slow_query_jjc_ranking(**kwargs):
            started.set()
            await gate.wait()
            return {"code": 0, "defaultWeek": 49, "cache_time": 1796583610, "data": []}

        async def fake_get_kungfu(**kwargs):
            return {"kungfu_statistics": {"top_50": {"total_valid_count": 1}}}

        async def fake_send_image(bot, event, stats, week_info, show_legendary):
            sent_messages.append("image_sent")

        register_jjc_ranking(
            FakeMatcher(),
            query_jjc_ranking=slow_query_jjc_ranking,
            calculate_season_week_info=lambda w, t: "第5周",
            get_ranking_kungfu_data=fake_get_kungfu,
            save_ranking_stats=lambda *a, **k: None,
            generate_split_ranking_images=fake_send_image,
            generate_combined_ranking_image=fake_send_image,
        )

        handler = handlers[0]
        bot = MagicMock()
        bot.send = AsyncMock(side_effect=lambda event, msg: sent_messages.append(msg))
        event = SimpleNamespace(get_plaintext=lambda: "竞技排名")

        task1 = asyncio.create_task(handler(bot, event))
        await started.wait()

        # Second concurrent invocation should be rejected immediately.
        await handler(bot, event)
        self.assertTrue(any("正在进行中" in str(m) for m in sent_messages))

        gate.set()
        await task1
        self.assertIn("image_sent", sent_messages)

        # After completion, a subsequent invocation should proceed normally.
        sent_messages.clear()
        await handler(bot, event)
        self.assertIn("image_sent", sent_messages)
        self.assertFalse(any("正在进行中" in str(m) for m in sent_messages))


class TestSafeBotSendProactiveFallback(unittest.IsolatedAsyncioTestCase):
    async def test_passive_reply_failure_falls_back_to_proactive_send_and_remembers(self):
        from nonebot.adapters.qq import Bot as QQBot
        from nonebot.adapters.qq.config import BotInfo

        adapter = MagicMock()
        adapter.get_name.return_value = "QQ"
        qq_bot = MagicMock(spec=QQBot)
        qq_bot.adapter = adapter
        qq_bot.bot_info = BotInfo(id="102030", token="", secret="sec")
        qq_bot.send = AsyncMock(side_effect=RuntimeError("passive reply expired"))
        qq_bot.send_to_group = AsyncMock(return_value={"id": "proactive-1"})

        event = SimpleNamespace(group_openid="GROUP_OPENID_EXPIRED", _reply_seq=1)

        res1 = await safe_bot_send(qq_bot, event, "first-after-expiry")
        self.assertEqual(res1, {"id": "proactive-1"})
        self.assertEqual(qq_bot.send.await_count, 1)
        self.assertEqual(qq_bot.send_to_group.await_count, 1)
        self.assertTrue(getattr(event, "_proactive_fallback", False))

        # Subsequent send on same event should go straight to proactive send without calling bot.send again.
        res2 = await safe_bot_send(qq_bot, event, "second-after-expiry")
        self.assertEqual(res2, {"id": "proactive-1"})
        self.assertEqual(qq_bot.send.await_count, 1)
        self.assertEqual(qq_bot.send_to_group.await_count, 2)


if __name__ == "__main__":
    unittest.main()
