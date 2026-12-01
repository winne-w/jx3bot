"""Isolated async adapter contracts; no requests reach the upstream service."""
import asyncio
import json
import httpx
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.infra.tuilan_kungfu_client import KungfuQueryError, TuilanKungfuClient
from src.utils.tuilan_request import tuilan_request


IDENTITY = {"game_role_id": "42", "zone": "电信区", "server": "测试服", "name": "测试角色"}
SCOPE = {"season_id": "测试赛季", "season_start": 100, "pvp_type": 3, "algorithm_version": 1}


class QueryTokenMismatchTests(unittest.IsolatedAsyncioTestCase):
    async def check(self, info, code="identity_mismatch", identity=None):
        http = SimpleNamespace(arequest_json=AsyncMock(return_value={"code": 0, "data": {"role_info": info}}))
        client = TuilanKungfuClient(http_client=http, request_delay=(0, 0))
        before = dict(identity or dict(IDENTITY, global_role_id="SK01-stored"))
        with self.assertRaises(KungfuQueryError) as error:
            await client.query(before, SCOPE)
        self.assertEqual(error.exception.code, code)
        self.assertEqual(str(error.exception), code)
        self.assertEqual(http.arequest_json.await_count, 1)
        self.assertEqual(before, identity or dict(IDENTITY, global_role_id="SK01-stored"))

    def complete(self, **overrides):
        return dict(role_id="42", name="测试角色", zone="电信区", server="测试服",
                    global_role_id="SK01-current", **overrides)

    async def test_complete_exact_locator_has_a_distinct_non_success_reason(self):
        await self.check(self.complete(), "query_token_mismatch")
        info = self.complete()
        info.update(roleId=42, role_name="测试角色", roleName="测试角色", globalRoleId="SK01-current")
        await self.check(info, "query_token_mismatch")

    async def test_each_missing_or_changed_locator_field_cannot_open_fallback(self):
        for key in ("role_id", "name", "server", "zone"):
            for value in (None, "", "different"):
                with self.subTest(key=key, value=value):
                    info = self.complete()
                    info[key] = value
                    await self.check(info)
            info = self.complete()
            del info[key]
            await self.check(info)

    async def test_conflicting_aliases_are_not_a_query_token_exception(self):
        for alias, value in (("roleId", "43"), ("role_name", "other-name"),
                             ("roleName", "other-name"), ("globalRoleId", "SK01-other")):
            with self.subTest(alias=alias):
                info = self.complete()
                info[alias] = value
                await self.check(info)

    async def test_malformed_query_token_cannot_become_classification_permission(self):
        for token in ("123", "SK01-", "SK01-空", " SK01-current", "SK01-current ",
                      "SK01-a\nb", "SK01-a\x7f", "SK01-" + "x" * 252):
            with self.subTest(token=token):
                info = self.complete()
                info["global_role_id"] = token
                await self.check(info)

    async def test_conflicting_secondary_alias_is_rejected_even_if_primary_matches_stored(self):
        info = self.complete()
        info.update(global_role_id="SK01-stored", globalRoleId="SK01-other")
        await self.check(info)


def indicator(**info):
    role = dict(role_id="42", global_role_id="SK01-example", server="测试服", zone="电信区")
    role.update(info)
    return {"code": 0, "data": {"role_info": role, "indicator": [
        {"type": "3c", "metrics": [{"pvp_type": 3, "kungfu": "bingxin", "win_count": 10,
                                    "items": [{"name": "sample"}]}]}]}}


class TuilanKungfuClientTests(unittest.IsolatedAsyncioTestCase):
    def adapter(self, responses, **kwargs):
        http = SimpleNamespace(arequest_json=AsyncMock(side_effect=responses))
        client = TuilanKungfuClient(http_client=http, request_delay=(0, 0), **kwargs)
        return client, http

    async def test_foreground_and_background_queries_share_one_serial_request_path(self):
        entered, release = asyncio.Event(), asyncio.Event()
        active, maximum = 0, 0
        async def response(*args, **kwargs):
            nonlocal active, maximum
            active += 1
            maximum = max(maximum, active)
            entered.set()
            await release.wait()
            active -= 1
            return indicator(global_role_id=None)
        http = SimpleNamespace(arequest_json=AsyncMock(side_effect=response))
        client = TuilanKungfuClient(http_client=http, request_delay=(0, 0))
        first = asyncio.create_task(client.query(IDENTITY, SCOPE))
        await entered.wait()
        second = asyncio.create_task(client.query(IDENTITY, SCOPE))
        await asyncio.sleep(0.01)
        release.set()
        await asyncio.gather(first, second)
        self.assertEqual(maximum, 1)
        self.assertEqual(http.arequest_json.await_count, 2)

    async def test_two_basic_requests_only_and_raw_result_for_shared_classifier(self):
        matches = [{"won": True, "kungfu": "bingxin"}]
        client, http = self.adapter([indicator(), {"code": 0, "data": matches}])
        result = await client.query(IDENTITY, SCOPE)
        self.assertEqual(result["matches"], matches)
        self.assertEqual(result["indicator_data"], indicator()["data"])
        self.assertLessEqual(result["requested_at"], result["verified_at"])
        calls = http.arequest_json.await_args_list
        self.assertEqual(len(calls), 2)
        self.assertTrue(calls[0].args[1].endswith("/role/indicator"))
        self.assertTrue(calls[1].args[1].endswith("/3c/mine/match/history"))
        self.assertEqual(json.loads(calls[1].kwargs["content"])["size"], 40)
        self.assertEqual(json.loads(calls[1].kwargs["content"])["global_role_id"], "SK01-example")

    async def test_legacy_and_async_build_identical_signed_utf8_request(self):
        client, http = self.adapter([indicator(global_role_id=None)])
        with patch("src.utils.tuilan_request.datetime.datetime") as clock, \
                patch("src.infra.http_client.HttpClient.request_json", return_value={"code": 0}) as legacy:
            clock.now.return_value.strftime.return_value = "20261106143000000"
            tuilan_request("https://local.test/indicator", {"role_id": "42", "zone": "电信区", "server": "测试服"})
            await client.query(IDENTITY, SCOPE)
        old, new = legacy.call_args.kwargs, http.arequest_json.call_args.kwargs
        self.assertEqual(old["headers"], new["headers"])
        self.assertEqual(old["content"], new["content"])
        self.assertEqual(json.loads(new["content"])["server"], "测试服")

    async def test_empty_history_and_general_history_failure_keep_indicator_fallback(self):
        for response in ({"code": 0, "data": []}, {"error": "request_failed"},
                         {"status_code": 500, "error": "http_status_500"}, {"code": -2, "msg": "temporary"}):
            with self.subTest(response=response):
                client, http = self.adapter([indicator(), response])
                result = await client.query(IDENTITY, SCOPE)
                self.assertEqual(result["matches"], [])
                self.assertTrue(result["indicator_data"])
                self.assertEqual(http.arequest_json.await_count, 2)
                if response.get("error") or response.get("code") != 0:
                    self.assertTrue(result["history_error_code"])

    async def test_indicator_failure_is_not_successful_empty_data(self):
        for response in ({"error": "request_failed"}, {"code": 0, "data": {}}, {"code": 5}):
            client, http = self.adapter([response])
            with self.assertRaises(KungfuQueryError):
                await client.query(IDENTITY, SCOPE)
            self.assertEqual(http.arequest_json.await_count, 1)

    async def test_missing_sk01_does_not_guess_history_identifier(self):
        client, http = self.adapter([indicator(global_role_id="123456")])
        result = await client.query(IDENTITY, SCOPE)
        self.assertEqual(result["matches"], [])
        self.assertEqual(http.arequest_json.await_count, 1)

    async def test_explicit_identity_mismatch_rejects_before_history(self):
        for info in ({"role_id": "other"}, {"server": "其他服"}, {"zone": "其他区"}):
            client, http = self.adapter([indicator(**info)])
            with self.assertRaises(KungfuQueryError) as error:
                await client.query(IDENTITY, SCOPE)
            self.assertEqual(error.exception.code, "identity_mismatch")
            self.assertEqual(http.arequest_json.await_count, 1)
        client, _ = self.adapter([indicator()])
        with self.assertRaises(KungfuQueryError):
            await client.query(dict(IDENTITY, global_role_id="SK01-other"), SCOPE)

    async def test_missing_optional_old_response_fields_does_not_change_legacy_contract(self):
        client, _ = self.adapter([{"code": 0, "data": {"role_info": {"role_id": "42"}, "indicator": []}}])
        self.assertEqual((await client.query(IDENTITY, SCOPE))["matches"], [])

    async def test_explicit_scope_conflict_is_rejected_but_missing_season_is_allowed(self):
        response = indicator()
        response["data"]["season_id"] = "different-season"
        client, http = self.adapter([response])
        with self.assertRaises(KungfuQueryError) as error:
            await client.query(IDENTITY, SCOPE)
        self.assertEqual(error.exception.code, "scope_mismatch")
        self.assertEqual(http.arequest_json.await_count, 1)

    async def test_auth_and_rate_limit_never_fall_back_on_history(self):
        responses = [{"status_code": 401}, {"status_code": 403},
                     {"code": -1, "msg": "请重新登录"},
                     {"status_code": 429, "retry_after": "12"},
                     {"status_code": 429, "retry_after": "999999"}]
        for response in responses:
            with self.subTest(response=response):
                client, http = self.adapter([indicator(), response])
                with self.assertRaises(KungfuQueryError) as error:
                    await client.query(IDENTITY, SCOPE)
                self.assertEqual(http.arequest_json.await_count, 2)
                if response.get("status_code") == 429:
                    self.assertEqual(error.exception.code, "rate_limited")
                    self.assertLessEqual(error.exception.retry_after, 3600)
                else:
                    self.assertTrue(error.exception.auth)
                    self.assertGreaterEqual(error.exception.retry_after, 300)

    async def test_default_transport_disables_internal_retries(self):
        self.assertEqual(TuilanKungfuClient().http_client.retries, 0)

    async def test_request_deadline_cancels_await_and_prevents_next_endpoint(self):
        cancelled = asyncio.Event()
        async def hangs(*args, **kwargs):
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()
        http = SimpleNamespace(arequest_json=AsyncMock(side_effect=hangs))
        client = TuilanKungfuClient(http_client=http, request_delay=(0, 0),
                                   request_timeout=0.02, attempt_timeout=0.08)
        started = time.monotonic()
        with self.assertRaises(KungfuQueryError) as error:
            await client.query(IDENTITY, SCOPE)
        self.assertEqual(error.exception.code, "request_timeout")
        self.assertLess(time.monotonic() - started, 0.3)
        self.assertTrue(cancelled.is_set())
        self.assertEqual(http.arequest_json.await_count, 1)

    async def test_attempt_deadline_includes_random_wait_before_first_request(self):
        client, http = self.adapter([indicator()], attempt_timeout=0.02)
        client.request_delay = (1, 3)
        with self.assertRaises(KungfuQueryError) as error:
            await client.query(IDENTITY, SCOPE)
        self.assertEqual(error.exception.code, "attempt_timeout")
        self.assertEqual(http.arequest_json.await_count, 0)

    async def test_explicit_cancellation_propagates_without_followup_request(self):
        started, cancelled = asyncio.Event(), asyncio.Event()
        async def hangs(*args, **kwargs):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()
        http = SimpleNamespace(arequest_json=AsyncMock(side_effect=hangs))
        client = TuilanKungfuClient(http_client=http, request_delay=(0, 0))
        task = asyncio.create_task(client.query(IDENTITY, SCOPE))
        await started.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(cancelled.is_set())
        self.assertEqual(http.arequest_json.await_count, 1)

    async def test_random_wait_before_each_request_applies_across_roles(self):
        value, starts, waits = [0.0], [], []
        async def sleep(seconds):
            waits.append(seconds)
            value[0] += seconds
        async def request(*args, **kwargs):
            starts.append(value[0])
            if args[1].endswith("/role/indicator"):
                return indicator(role_id=json.loads(kwargs["content"])["role_id"])
            return {"code": 0, "data": []}
        client = TuilanKungfuClient(http_client=SimpleNamespace(arequest_json=request), sleep=sleep)
        with patch("src.infra.tuilan_kungfu_client.random.uniform", side_effect=[1, 3, 1.5, 2.5]) as uniform:
            await client.query(IDENTITY, SCOPE)
            await client.query(dict(IDENTITY, game_role_id="43"), SCOPE)
        self.assertEqual(starts, [1, 4, 5.5, 8])
        self.assertEqual(waits, [1, 3, 1.5, 2.5])
        self.assertEqual(uniform.call_args_list, [unittest.mock.call(1, 3)] * 4)

    async def test_cancellation_during_random_wait_does_not_send_request(self):
        waiting = asyncio.Event()
        async def sleep(seconds):
            waiting.set()
            await asyncio.Event().wait()
        http = SimpleNamespace(arequest_json=AsyncMock())
        client = TuilanKungfuClient(http_client=http, sleep=sleep)
        task = asyncio.create_task(client.query(IDENTITY, SCOPE))
        await asyncio.wait_for(waiting.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        http.arequest_json.assert_not_awaited()


class RealAsyncTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_total_deadline_cancels_slow_body_in_existing_http_client(self):
        closed = asyncio.Event()
        class SlowBody(httpx.AsyncByteStream):
            async def __aiter__(self):
                try:
                    yield b"{"
                    await asyncio.Event().wait()
                finally:
                    closed.set()
        async def handle(request):
            return httpx.Response(200, stream=SlowBody())
        real_client = httpx.AsyncClient
        def isolated_client(**kwargs):
            return real_client(transport=httpx.MockTransport(handle), **kwargs)
        adapter = TuilanKungfuClient(request_delay=(0, 0), request_timeout=0.02, attempt_timeout=0.1)
        with patch("src.infra.http_client.httpx.AsyncClient", side_effect=isolated_client):
            with self.assertRaises(KungfuQueryError) as error:
                await adapter.query(IDENTITY, SCOPE)
        self.assertEqual(error.exception.code, "request_timeout")
        self.assertTrue(closed.is_set())

    async def test_existing_async_transport_preserves_rate_limit_retry_header(self):
        async def handle(request):
            return httpx.Response(429, headers={"Retry-After": "17"}, json={"code": 429})
        real_client = httpx.AsyncClient
        def isolated_client(**kwargs):
            return real_client(transport=httpx.MockTransport(handle), **kwargs)
        adapter = TuilanKungfuClient(request_delay=(0, 0))
        with patch("src.infra.http_client.httpx.AsyncClient", side_effect=isolated_client):
            with self.assertRaises(KungfuQueryError) as error:
                await adapter.query(IDENTITY, SCOPE)
        self.assertEqual(error.exception.code, "rate_limited")
        self.assertEqual(error.exception.retry_after, 17)

    async def test_history_request_timeout_preserves_legacy_indicator_fallback(self):
        async def request(method, url, **kwargs):
            if url.endswith("/role/indicator"):
                return indicator()
            raise asyncio.TimeoutError
        adapter = TuilanKungfuClient(http_client=SimpleNamespace(arequest_json=request), request_delay=(0, 0))
        result = await adapter.query(IDENTITY, SCOPE)
        self.assertEqual(result["matches"], [])
        self.assertEqual(result["history_error_code"], "request_timeout")


class ImportTimeKungfuClientTests(unittest.TestCase):
    def test_construct_before_running_loop_then_contend_in_runtime_loop(self):
        construction_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(construction_loop)
        client = TuilanKungfuClient(http_client=SimpleNamespace(), request_delay=(0, 0))
        construction_loop.close()
        asyncio.set_event_loop(None)
        async def exercise():
            entered, release = asyncio.Event(), asyncio.Event()
            async def response(*args, **kwargs):
                entered.set()
                await release.wait()
                return indicator(global_role_id=None)
            client.http_client = SimpleNamespace(arequest_json=AsyncMock(side_effect=response))
            first = asyncio.create_task(client.query(IDENTITY, SCOPE))
            await entered.wait()
            second = asyncio.create_task(client.query(IDENTITY, SCOPE))
            await asyncio.sleep(0.01)
            release.set()
            await asyncio.gather(first, second)
        asyncio.run(exercise())
