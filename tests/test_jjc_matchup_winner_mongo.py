"""Winner-filter semantics against an explicitly isolated local MongoDB."""
import os
import unittest
from urllib.parse import urlsplit
from uuid import uuid4

from motor.motor_asyncio import AsyncIOMotorClient

from src.services.jx3.jjc_matchup import JjcMatchupService
from src.storage.mongo_repos.jjc_match_fact_repo import JjcMatchFactRepo
from tests.test_jjc_match_fact_repo import _matchup_fact, _matchup_tombstone


A = [10080, 10062, 10028]
B = [10242, 10014, 10447]
MIRROR = [10080, 10242, 10062]


def checked_test_uri(uri):
    parsed = urlsplit(uri)
    if (parsed.scheme != "mongodb" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
            or parsed.port != 27029 or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.path not in {"", "/"}):
        raise ValueError("requires explicit isolated loopback Mongo on port 27029")
    return uri


@unittest.skipUnless(os.environ.get("JJC_TEST_MONGO_URI"), "explicit isolated local Mongo URI required")
class TestJjcMatchupWinnerMongo(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        uri = checked_test_uri(os.environ["JJC_TEST_MONGO_URI"])
        self.client = AsyncIOMotorClient(uri, serverSelectionTimeoutMS=3000)
        await self.client.admin.command("ping")
        self.db_name = "jjc_matchup_winner_test_" + uuid4().hex
        self.db = self.client[self.db_name]
        self.service = JjcMatchupService(JjcMatchFactRepo(db=self.db))
        self.addAsyncCleanup(self._cleanup_database)

    async def _cleanup_database(self):
        try:
            await self.client.drop_database(self.db_name)
        finally:
            self.client.close()

    async def _search(self, **changes):
        request = {
            "start_time": 100, "end_time": 300, "score_min": 2400, "score_max": 2600,
            "team_a_kungfu_ids": [10080], "team_b_kungfu_ids": [10242],
            "page": 1, "page_size": 20,
        }
        request.update(changes)
        result = await self.service.search(request)
        self.assertEqual(result["total"], result["statistics"]["match_count"])
        self.assertEqual(result["has_more"], result["page"] * result["page_size"] < result["total"])
        return result

    @staticmethod
    def _directions(result):
        return {item["match_id"]: item["matched_orientations"] for item in result["items"]}

    def _assert_winner_statistics(self, result, side, count, missing=0):
        self.assertEqual(result["normalized_filters"]["winner_side"], side)
        self.assertEqual(result["statistics"], {
            "match_count": count, "orientation_sample_count": count,
            "bidirectional_match_count": 0,
            "team_a_wins": count if side == "a" else 0,
            "team_b_wins": count if side == "b" else 0,
            "team_a_win_rate": (100.0 if side == "a" else 0.0) if count else None,
            "team_b_win_rate": (100.0 if side == "b" else 0.0) if count else None,
            "missing_score_match_count": missing,
        })

    async def test_forward_reverse_and_both_source_winners(self):
        await self.db.jjc_match_facts.insert_many([
            _matchup_fact(1, 201, A, B, team1_won=True),
            _matchup_fact(2, 202, A, B, team1_won=False),
            _matchup_fact(3, 203, B, A, team1_won=True),
            _matchup_fact(4, 204, B, A, team1_won=False),
        ])
        a = await self._search(winner_side="a")
        b = await self._search(winner_side="b")
        self.assertEqual(self._directions(a), {4: ["reverse"], 1: ["forward"]})
        self.assertEqual(self._directions(b), {3: ["reverse"], 2: ["forward"]})
        self._assert_winner_statistics(a, "a", 2)
        self._assert_winner_statistics(b, "b", 2)
        default = await self._search()
        explicit_all = await self._search(winner_side="all")
        self.assertEqual(default, explicit_all)
        self.assertEqual(default["total"], 4)
        self.assertEqual(default["statistics"]["team_a_win_rate"], 50.0)

    async def test_mirror_prunes_losing_orientation_without_duplicating_matches(self):
        await self.db.jjc_match_facts.insert_many([
            _matchup_fact(1, 201, MIRROR, MIRROR, team1_won=True),
            _matchup_fact(2, 202, MIRROR, MIRROR, team1_won=False),
        ])
        for side, expected in (
            ("a", {2: ["reverse"], 1: ["forward"]}),
            ("b", {2: ["forward"], 1: ["reverse"]}),
        ):
            with self.subTest(side=side):
                result = await self._search(winner_side=side, team_b_kungfu_ids=[10080])
                self.assertEqual(self._directions(result), expected)
                self._assert_winner_statistics(result, side, 2)
        all_result = await self._search(team_b_kungfu_ids=[10080])
        self.assertEqual(all_result["statistics"]["bidirectional_match_count"], 2)
        self.assertEqual(all_result["statistics"]["orientation_sample_count"], 4)

    async def test_single_empty_configuration_matches_winner_or_its_opponent(self):
        await self.db.jjc_match_facts.insert_many([
            _matchup_fact(1, 201, A, B, team1_won=True),
            _matchup_fact(2, 202, B, A, team1_won=True),
        ])
        cases = (
            ({"team_a_kungfu_ids": [], "team_b_kungfu_ids": [10242]}, "a", {1: ["forward"]}),
            ({"team_a_kungfu_ids": [], "team_b_kungfu_ids": [10242]}, "b", {2: ["reverse"]}),
            ({"team_a_kungfu_ids": [10080], "team_b_kungfu_ids": []}, "a", {1: ["forward"]}),
            ({"team_a_kungfu_ids": [10080], "team_b_kungfu_ids": []}, "b", {2: ["reverse"]}),
        )
        for configurations, side, expected in cases:
            with self.subTest(configurations=configurations, side=side):
                result = await self._search(winner_side=side, **configurations)
                self.assertEqual(self._directions(result), expected)
                self._assert_winner_statistics(result, side, 1)

    async def test_missing_counts_follow_winner_filter_including_mirrored_facts(self):
        await self.db.jjc_match_facts.insert_many([
            _matchup_fact(1, 201, A, B, team1_scores=[2500, None, 2500], team1_won=True),
            _matchup_fact(2, 202, A, B, team1_scores=[2500, None, 2500], team1_won=False),
            _matchup_fact(3, 203, MIRROR, MIRROR, team1_scores=[2500, None, 2500]),
            _matchup_tombstone(4),
        ])
        for side in ("a", "b"):
            result = await self._search(winner_side=side)
            self.assertEqual(result["items"], [])
            self._assert_winner_statistics(result, side, 0, missing=2)
        self.assertEqual((await self._search())["statistics"]["missing_score_match_count"], 3)

    async def test_filter_precedes_pagination_and_has_stable_unique_order(self):
        await self.db.jjc_match_facts.insert_many([
            _matchup_fact(index + 1, 200 + index, A, B, team1_won=index % 2 == 0)
            for index in range(43)
        ])
        first = await self._search(winner_side="a")
        second = await self._search(winner_side="a", page=2)
        past_end = await self._search(winner_side="a", page=3)
        expected_ids = list(range(43, 0, -2))
        self.assertEqual([item["match_id"] for item in first["items"]], expected_ids[:20])
        self.assertEqual([item["match_id"] for item in second["items"]], expected_ids[20:])
        self.assertEqual(past_end["items"], [])
        for page in (first, second, past_end):
            self._assert_winner_statistics(page, "a", 22)
        self.assertTrue(first["has_more"])
        self.assertFalse(second["has_more"])

    async def test_empty_result_and_score_time_boundaries(self):
        await self.db.jjc_match_facts.insert_many([
            _matchup_fact(1, 100, A, B, [2400] * 3, [2400] * 3),
            _matchup_fact(2, 200, A, B),
            _matchup_fact(3, 150, A, B, [2600] * 3, [2600] * 3),
        ])
        a = await self._search(winner_side="a", end_time=200)
        self.assertEqual(self._directions(a), {1: ["forward"]})
        self._assert_winner_statistics(a, "a", 1)
        b = await self._search(winner_side="b")
        self.assertEqual(b["items"], [])
        self._assert_winner_statistics(b, "b", 0)
