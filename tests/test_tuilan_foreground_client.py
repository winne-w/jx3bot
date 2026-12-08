from __future__ import annotations

import asyncio
import json
import time
import unittest
from unittest.mock import patch

import httpx

from src.infra.tuilan_foreground_client import (
    DEFAULT_CONNECT_TIMEOUT_SECONDS,
    DEFAULT_KEEPALIVE_EXPIRY_SECONDS,
    TuilanForegroundClient,
)


class _DummyResponse:
    def __init__(self, payload: dict, status_code: int = 200) -> None:
        self.status_code = status_code
        self._body = json.dumps(payload).encode("utf-8")
        self.closed = False

    async def aread(self) -> bytes:
        return self._body

    async def aclose(self) -> None:
        self.closed = True


class _CaptureAsyncClient:
    def __init__(self, response: _DummyResponse | None = None, *, error: Exception | None = None) -> None:
        self.response = response or _DummyResponse({"code": 0, "data": {"ok": True}})
        self.error = error
        self.built_requests: list[dict] = []
        self.closed = False

    def build_request(self, method: str, url: str, *, headers=None, content=None, timeout=None):
        req = {
            "method": method,
            "url": url,
            "headers": headers,
            "content": content,
            "timeout": timeout,
        }
        self.built_requests.append(req)
        return req

    async def send(self, request, *, stream: bool = True):
        if self.error is not None:
            raise self.error
        return self.response

    async def aclose(self) -> None:
        self.closed = True


class TestTuilanForegroundClient(unittest.IsolatedAsyncioTestCase):
    async def test_default_client_configures_extended_keepalive_expiry(self):
        captured_kwargs = {}

        def fake_async_client(**kwargs):
            captured_kwargs.update(kwargs)
            return _CaptureAsyncClient()

        client = TuilanForegroundClient(
            endpoint_urls={"match_history": "https://m.pvp.xoyo.com/3c/mine/match/history"},
            signer=lambda params: ({}, json.dumps(params)),
        )
        with patch("src.infra.tuilan_foreground_client.httpx.AsyncClient", side_effect=fake_async_client):
            result = await client.request(
                "match_history",
                {"global_role_id": "role-1"},
                deadline=time.monotonic() + 10.0,
            )

        self.assertEqual(result, {"code": 0, "data": {"ok": True}})
        limits = captured_kwargs["limits"]
        self.assertEqual(limits.max_connections, 4)
        self.assertEqual(limits.max_keepalive_connections, 4)
        self.assertEqual(limits.keepalive_expiry, DEFAULT_KEEPALIVE_EXPIRY_SECONDS)
        self.assertEqual(limits.keepalive_expiry, 60.0)
        await client.aclose()

    async def test_connect_timeout_uses_default_five_seconds_within_budget(self):
        capture = _CaptureAsyncClient()
        client = TuilanForegroundClient(
            endpoint_urls={"match_history": "https://m.pvp.xoyo.com/3c/mine/match/history"},
            signer=lambda params: ({}, json.dumps(params)),
            client_factory=lambda: capture,
        )
        result = await client.request(
            "match_history",
            {"global_role_id": "role-1"},
            deadline=time.monotonic() + 10.0,
        )

        self.assertEqual(result, {"code": 0, "data": {"ok": True}})
        timeout = capture.built_requests[0]["timeout"]
        self.assertIsInstance(timeout, httpx.Timeout)
        self.assertEqual(timeout.connect, DEFAULT_CONNECT_TIMEOUT_SECONDS)
        self.assertEqual(timeout.connect, 5.0)
        self.assertGreater(timeout.read, 8.0)
        await client.aclose()

    async def test_connect_timeout_is_clamped_to_remaining_deadline(self):
        capture = _CaptureAsyncClient()
        client = TuilanForegroundClient(
            endpoint_urls={"role_indicator": "https://m.pvp.xoyo.com/role/indicator"},
            signer=lambda params: ({}, json.dumps(params)),
            client_factory=lambda: capture,
        )
        await client.request(
            "role_indicator",
            {"role_id": "1"},
            deadline=time.monotonic() + 1.5,
        )

        timeout = capture.built_requests[0]["timeout"]
        self.assertLessEqual(timeout.connect, 1.5)
        self.assertAlmostEqual(timeout.connect, timeout.read, places=3)
        await client.aclose()

    async def test_connect_timeout_exception_still_maps_to_asyncio_timeout_error(self):
        capture = _CaptureAsyncClient(error=httpx.ConnectTimeout("timed out"))
        client = TuilanForegroundClient(
            endpoint_urls={"match_history": "https://m.pvp.xoyo.com/3c/mine/match/history"},
            signer=lambda params: ({}, json.dumps(params)),
            client_factory=lambda: capture,
        )
        with self.assertRaises(asyncio.TimeoutError):
            await client.request(
                "match_history",
                {"global_role_id": "role-1"},
                deadline=time.monotonic() + 10.0,
            )
        await client.aclose()


if __name__ == "__main__":
    unittest.main()
