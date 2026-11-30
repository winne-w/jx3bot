"""A local vote is historical evidence, never a fresh profile publication."""
import asyncio
import copy
import unittest
from unittest.mock import AsyncMock, Mock

from src.services.jx3.jjc_ranking_local_kungfu import JjcRankingLocalKungfuService


class LocalKungfuTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.anchor = 2_000_000
        self.scope = {"season_id": "test-season", "season_start": 1_000_000,
                      "pvp_type": 3, "algorithm_version": 1}
        self.member = {"rank": 1, "server": "new-server", "name": "new-name",
                       "role_id": "new-local-id", "found": False,
                       "kungfu": None, "kungfu_unknown_reason": "expired"}
        self.verified = {"status": "verified", "global_id": "90001",
                         "ranking_identity_evidence": {"global_id": "90001", "kind": "local_replay",
                                                       "scope": self.scope, "anchor": self.anchor}}
        self.repo = Mock()
        self.repo.read_recent_wins = AsyncMock(return_value=self.observation([10081] * 3))
        self.service = JjcRankingLocalKungfuService(self.repo, clock=lambda: self.anchor + 100)

    def observation(self, ids):
        pinyins = {10081: "bingxin", 10080: "yunshang"}
        return {"status": "ok", "samples": [
            {"match_id": 100 + n, "match_time": self.anchor - n - 1,
             "kungfu_id": value, "kungfu": pinyins[value], "roster_complete": True}
            for n, value in enumerate(ids)],
            "window_start": self.scope["season_start"], "window_end": self.anchor,
            "observed_from": self.anchor + 99, "observed_to": self.anchor + 100,
            "fingerprint": "observation-revision"}

    async def resolve(self):
        return await self.service.resolve(self.member, self.verified, self.scope, self.anchor,
                                          fallback_reason="expired")

    async def test_success_keeps_real_match_time_and_never_mutates_inputs(self):
        member, verified = copy.deepcopy(self.member), copy.deepcopy(self.verified)
        result = await self.resolve()
        self.assertTrue(result["found"])
        self.assertEqual((result["kungfu"], result["kungfu_id"]), ("冰心诀", 10081))
        self.assertEqual((result["kungfu_source"], result["kungfu_freshness"], result["kungfu_acquisition"]),
                         ("local_match_history", "local_history", "local"))
        self.assertIsNone(result["kungfu_verified_at"])
        self.assertIsNone(result["kungfu_publish_version"])
        self.assertEqual(result["kungfu_fallback_reason"], "expired")
        self.assertEqual(result["kungfu_history_evidence"]["observed_at"], self.anchor - 1)
        self.assertEqual(result["kungfu_history_evidence"]["sample_count"], 3)
        self.assertEqual(result["kungfu_history_evidence"]["winning_count"], 3)
        self.assertEqual(result["kungfu_history_evidence"]["algorithm"], "recent_wins_v2")
        self.assertEqual(result["kungfu_history_evidence"]["algorithm_version"], 2)
        self.assertEqual(result["kungfu_history_evidence"]["scope"], self.scope)
        self.assertEqual(result["kungfu_history_evidence"]["partial_roster_count"], 0)
        self.assertEqual(result["kungfu_history_evidence"]["partial_roster_match_ids"], [])
        self.assertEqual((self.member, self.verified), (member, verified))
        self.assertEqual([call[0] for call in self.repo.method_calls], ["read_recent_wins"])

    async def test_partial_rosters_count_all_sampled_wins_without_changing_majority(self):
        data = self.observation([10081] * 6 + [10080] * 4)
        for index in (0, 6, 9):
            data["samples"][index]["roster_complete"] = False
        self.repo.read_recent_wins.return_value = data
        before = copy.deepcopy(data)
        result = await self.resolve()
        self.assertTrue(result["found"])
        evidence = result["kungfu_history_evidence"]
        self.assertEqual((evidence["sample_count"], evidence["winning_count"]), (10, 6))
        self.assertEqual(evidence["partial_roster_count"], 3)
        self.assertEqual(evidence["partial_roster_match_ids"], [100, 106, 109])
        self.assertEqual(evidence["observed_at"], self.anchor - 1)
        self.assertEqual(before, data)

    async def test_roster_flag_requires_explicit_boolean_for_every_sample(self):
        for flag in (None, 0, 1, "false", "true", [], {}):
            data = self.observation([10081] * 3)
            data["samples"][1]["roster_complete"] = flag
            self.repo.read_recent_wins.return_value = data
            with self.subTest(flag=flag):
                self.assertEqual((await self.resolve())["reason"], "evidence_conflict")
        data = self.observation([10081] * 3)
        data["samples"][1].pop("roster_complete")
        self.repo.read_recent_wins.return_value = data
        self.assertEqual((await self.resolve())["reason"], "evidence_conflict")

    async def test_unverified_or_cross_scope_identity_never_reads_history(self):
        verified = copy.deepcopy(self.verified)
        for change in ({"status": "unknown"}, {"global_id": "SK01-not-a-number"},
                       {"ranking_identity_evidence": {}},
                       {"ranking_identity_evidence": {**self.verified["ranking_identity_evidence"],
                                                      "anchor": self.anchor - 1}}):
            with self.subTest(change=change):
                self.verified = {**copy.deepcopy(verified), **change}
                self.assertFalse((await self.resolve())["found"])
        self.repo.read_recent_wins.assert_not_awaited()

    async def test_six_four_majority_passes_five_five_tie_does_not(self):
        self.repo.read_recent_wins.return_value = self.observation([10081] * 6 + [10080] * 4)
        self.assertTrue((await self.resolve())["found"])
        self.repo.read_recent_wins.return_value = self.observation([10081] * 5 + [10080] * 5)
        result = await self.resolve()
        self.assertFalse(result["found"])
        self.assertEqual(result["reason"], "ambiguous_kungfu")

    async def test_two_samples_or_no_wins_cannot_classify(self):
        for ids, reason in (([], "no_wins"), ([10081, 10081], "insufficient_samples")):
            self.repo.read_recent_wins.return_value = self.observation(ids)
            result = await self.resolve()
            self.assertFalse(result["found"])
            self.assertEqual(result["reason"], reason)

    async def test_illegal_or_conflicting_id_never_changes_vote_denominator(self):
        data = self.observation([10081] * 3 + [10080])
        data["samples"][-1]["kungfu"] = "bingxin"
        self.repo.read_recent_wins.return_value = data
        result = await self.resolve()
        self.assertFalse(result["found"])
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_chinese_name_and_integer_string_id_are_canonical(self):
        data = self.observation([10081] * 3)
        for item in data["samples"]:
            item.update(kungfu="冰心诀", kungfu_id="10081")
        self.repo.read_recent_wins.return_value = data
        self.assertEqual((await self.resolve())["kungfu_id"], 10081)

    async def test_duplicate_or_future_or_out_of_window_sample_is_rejected(self):
        for kind in ("duplicate", "future", "old", "bool_id"):
            data = self.observation([10081] * 3)
            if kind == "duplicate":
                data["samples"][1]["match_id"] = data["samples"][0]["match_id"]
            elif kind == "future":
                data["samples"][1]["match_time"] = self.anchor + 1
            elif kind == "old":
                data["samples"][1]["match_time"] = self.scope["season_start"] - 1
            else:
                data["samples"][1]["kungfu_id"] = True
            self.repo.read_recent_wins.return_value = data
            with self.subTest(kind=kind):
                self.assertFalse((await self.resolve())["found"])

    async def test_failure_or_incomplete_observation_is_not_empty_history(self):
        for reason in ("history_scan_incomplete", "evidence_conflict", "local_history_timeout"):
            self.repo.read_recent_wins.return_value = {"status": "unknown", "reason": reason}
            self.assertEqual((await self.resolve())["reason"], reason)

    async def test_renaming_does_not_filter_previously_verified_global_history(self):
        data = self.observation([10081] * 3)
        for n, item in enumerate(data["samples"]):
            item.update(name="old-name-{}".format(n), server="old-server", role_id="old-local-id")
        self.repo.read_recent_wins.return_value = data
        self.assertTrue((await self.resolve())["found"])
        self.repo.read_recent_wins.assert_awaited_once_with("90001", self.scope, self.anchor)

    async def test_cancellation_propagates(self):
        self.repo.read_recent_wins.side_effect = asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            await self.resolve()

    async def test_window_and_observation_metadata_cannot_be_silently_repaired(self):
        for field, value in (("window_start", self.scope["season_start"] - 1),
                             ("window_end", self.anchor + 1), ("observed_to", self.anchor + 101),
                             ("fingerprint", "")):
            data = self.observation([10081] * 3)
            data[field] = value
            self.repo.read_recent_wins.return_value = data
            with self.subTest(field=field):
                self.assertEqual((await self.resolve())["reason"], "invalid_history_observation")

    async def test_more_than_ten_or_malformed_repo_rows_are_not_trimmed_into_majority(self):
        for samples in (self.observation([10081] * 11)["samples"], [None, None, None]):
            data = self.observation([10081] * 3)
            data["samples"] = samples
            self.repo.read_recent_wins.return_value = data
            self.assertEqual((await self.resolve())["reason"], "evidence_conflict")
