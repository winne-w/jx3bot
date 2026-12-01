import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.infra.tuilan_ranking_evidence_client import (
    RankingEvidenceError, TuilanRankingEvidenceClient,
)


class RankingEvidenceClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_retry_after_400_blocks_a_new_round_at_301_seconds(self):
        for field in ("retry_after", "retry_after_seconds"):
            with self.subTest(field=field):
                now = [0.0]
                http = SimpleNamespace(arequest_json=AsyncMock(return_value={"code": 429, field: "400"}))
                client = TuilanRankingEvidenceClient(http, interval=0, clock=lambda: now[0])
                with patch("src.infra.tuilan_ranking_evidence_client.build_tuilan_request", return_value=({}, "{}")):
                    await client.request("history", {"global_role_id": "SK01-FIXTURE-ORIGINAL", "size": 50, "cursor": 0})
                    now[0] = 301
                    with self.assertRaises(RankingEvidenceError) as error:
                        await client.request("replay", {"match_id": 2})
                self.assertEqual(http.arequest_json.await_count, 1)
                self.assertEqual(client.cooldown_until, 400)
                self.assertEqual(error.exception.retry_after, 99)

    async def test_retry_delay_invalid_values_default_and_large_values_are_bounded(self):
        for value, expected in ((None, 300), (True, 300), (False, 300), ("nan", 300),
                (float("inf"), 300), (-1, 300), (0, 300), ({}, 300), ("bad", 300), ("999999", 3600)):
            with self.subTest(value=value):
                http = SimpleNamespace(arequest_json=AsyncMock(return_value={"code": 429, "retry_after": value}))
                client = TuilanRankingEvidenceClient(http, interval=0, clock=lambda: 100)
                with patch("src.infra.tuilan_ranking_evidence_client.build_tuilan_request", return_value=({}, "{}")):
                    await client.request("replay", {"match_id": 1})
                self.assertEqual(client.cooldown_until, 100+expected)

    async def test_http_date_and_two_retry_fields_use_latest_valid_limit(self):
        from email.utils import formatdate
        http = SimpleNamespace(arequest_json=AsyncMock(return_value={"status_code": 429,
            "retry_after": formatdate(10400, usegmt=True), "retry_after_seconds": 12}))
        client = TuilanRankingEvidenceClient(http, interval=0, clock=lambda: 100, wall_clock=lambda: 10000)
        with patch("src.infra.tuilan_ranking_evidence_client.build_tuilan_request", return_value=({}, "{}")):
            await client.request("replay", {"match_id": 1})
        self.assertEqual(client.cooldown_until, 500)

    async def test_auth_failure_stops_subsequent_requests_without_messages(self):
        http = SimpleNamespace(arequest_json=AsyncMock(return_value={"status_code": 403, "error": True}))
        client = TuilanRankingEvidenceClient(http, interval=0)
        with patch("src.infra.tuilan_ranking_evidence_client.build_tuilan_request", return_value=({}, "{}")):
            self.assertEqual((await client.request("replay", {"match_id": 1}))["status_code"], 403)
            with self.assertRaisesRegex(RankingEvidenceError, "upstream_cooldown"):
                await client.request("replay", {"match_id": 2})
        http.arequest_json.assert_awaited_once()
        self.assertIs(http.arequest_json.call_args.kwargs["verify"], True)

    async def test_only_fixed_endpoints_and_exact_fields_are_allowed(self):
        http = SimpleNamespace(arequest_json=AsyncMock())
        client = TuilanRankingEvidenceClient(http)
        for endpoint, params in (("https://example.invalid", {}), ("replay", {"match_id": 1, "url": ""})):
            with self.assertRaises(RankingEvidenceError):
                await client.request(endpoint, params)
        http.arequest_json.assert_not_awaited()

    async def test_cancel_propagates_without_a_second_attempt(self):
        http = SimpleNamespace(arequest_json=AsyncMock(side_effect=asyncio.CancelledError()))
        client = TuilanRankingEvidenceClient(http, interval=0)
        with patch("src.infra.tuilan_ranking_evidence_client.build_tuilan_request", return_value=({}, "{}")):
            with self.assertRaises(asyncio.CancelledError):
                await client.request("replay", {"match_id": 1})
        http.arequest_json.assert_awaited_once()
