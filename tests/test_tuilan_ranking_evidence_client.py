import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.infra.tuilan_ranking_evidence_client import (
    RankingEvidenceError, TuilanRankingEvidenceClient,
)


class RankingEvidenceClientTests(unittest.IsolatedAsyncioTestCase):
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
