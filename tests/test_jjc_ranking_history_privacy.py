"""Both V1 member endpoints enforce the same history privacy boundary as V2."""
from copy import deepcopy
import importlib
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.services.jx3.jjc_ranking_display import public_display_member
from tests.test_jjc_ranking_local_history_view import history_member, view
from src.services.jx3.jjc_ranking_equipment import public_equipment_view


class RankingHistoryPrivacyTests(unittest.IsolatedAsyncioTestCase):
    def assert_public(self, row):
        self.assertNotIn("ranking_identity_evidence", row)
        self.assertEqual("local_history", row["kungfu_freshness"])
        proof = row["kungfu_history_evidence"]
        self.assertEqual(3, proof["sample_count"])
        self.assertEqual(["101", "102", "103"], proof["match_ids"])
        self.assertNotIn("raw", proof)
        self.assertNotIn("global_id", proof)
        self.assertNotIn("scope", proof)

    def test_shared_v1_v2_projection_keeps_internal_input_unchanged(self):
        member = history_member()
        before = deepcopy(member)
        self.assert_public(public_display_member(member))
        self.assert_public(public_equipment_view(view([member]))["members"][0])
        self.assertEqual(before, member)

    async def test_schema1_details_and_flat_members_do_not_expose_identity_proof(self):
        router = importlib.import_module("src.api.routers.jjc_ranking_stats")
        member = history_member()
        before = deepcopy(member)
        repo = SimpleNamespace(load_detail=AsyncMock(return_value={"members": [member]}),
            list_flat_members=AsyncMock(return_value={"items": [member], "total": 1}))
        with patch.object(router, "JjcRankingStatsRepo", return_value=repo), \
             patch.object(router, "_equipment_mode", new=AsyncMock(return_value=False)):
            details = await router.get_ranking_stats_details(timestamp="123", range_key="top_50",
                lane="dps", kungfu="山居剑意", equipment_contract=None, expected_view_revision=None)
            flat = await router.get_ranking_stats_flat_members(timestamp="123", range_key="top_50",
                equipment_contract=None, expected_view_revision=None)
        self.assertEqual(0, details["status_code"])
        self.assertEqual(0, flat["status_code"])
        self.assert_public(details["data"]["members"][0])
        self.assert_public(flat["data"]["items"][0])
        self.assertEqual(before, member)
