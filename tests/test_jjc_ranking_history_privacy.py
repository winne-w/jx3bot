"""Both V1 member endpoints enforce the same history privacy boundary as V2."""
from copy import deepcopy
import importlib
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.services.jx3.jjc_ranking_display import public_display_member
from tests.test_jjc_ranking_local_history_view import history_member, partial_history_member, view
from src.services.jx3.jjc_ranking_equipment import public_equipment_view
from src.utils.jjc_ranking_public import public_history_evidence


class RankingHistoryPrivacyTests(unittest.IsolatedAsyncioTestCase):
    def test_v2_partial_metadata_survives_both_projections_without_private_fields(self):
        member = partial_history_member(partial_ids=(101, 103))
        proof = member["kungfu_history_evidence"]
        proof.update(source_locator={"private": "server/name"},
                     canonical_identity_id="private-canonical", raw={"private": "response"})
        before = deepcopy(member)
        for row in (public_display_member(member), public_equipment_view(view([member]))["members"][0]):
            self.assert_public(row)
            public = row["kungfu_history_evidence"]
            self.assertEqual(2, public["partial_roster_count"])
            self.assertEqual(["101", "103"], public["partial_roster_match_ids"])
            self.assertNotIn("source_locator", public)
            self.assertNotIn("canonical_identity_id", public)
        self.assertEqual(before, member)

    def test_public_partial_metadata_is_a_single_validated_bounded_group(self):
        original = partial_history_member()["kungfu_history_evidence"]
        invalid = [
            {"partial_roster_count": value} for value in (True, "1", 1.0, -1, 4, None)
        ] + [
            {"partial_roster_match_ids": value}
            for value in (None, "101", [], [101, 101], [999], [True], [1.0], list(range(11)))
        ] + [
            {"sample_count": value} for value in (True, "3", 2, 11, None)
        ] + [
            {"match_ids": value} for value in ([101, 101, 103], [101], [True, 102, 103], None)
        ] + [
            {"algorithm_version": value} for value in (True, "2", 1, None)
        ] + [{"algorithm": "recent_wins_v1"},
             {"partial_roster_count": 2, "partial_roster_match_ids": [101, "101"]},
             {"partial_roster_count": 2, "partial_roster_match_ids": [101, 999]}]
        for changes in invalid:
            evidence = deepcopy(original)
            evidence.update(changes)
            with self.subTest(changes=changes):
                public = public_history_evidence(evidence)
                self.assertNotIn("partial_roster_count", public)
                self.assertNotIn("partial_roster_match_ids", public)
        for field in ("partial_roster_count", "partial_roster_match_ids"):
            evidence = deepcopy(original)
            evidence.pop(field)
            public = public_history_evidence(evidence)
            self.assertNotIn("partial_roster_count", public)
            self.assertNotIn("partial_roster_match_ids", public)

    def test_v1_output_does_not_invent_partial_roster_fields(self):
        legacy = history_member()["kungfu_history_evidence"]
        before = public_history_evidence(legacy)
        legacy.update(partial_roster_count=1, partial_roster_match_ids=[101])
        self.assertEqual(before, public_history_evidence(legacy))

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
