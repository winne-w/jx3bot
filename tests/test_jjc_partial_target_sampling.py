"""A trusted target may vote with partial rosters; missing target data never may."""
import copy
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from src.services.jx3.jjc_match_fact import build_match_fact
from src.storage.mongo_repos.jjc_inspect_repo import JjcInspectRepo
from src.storage.mongo_repos.jjc_ranking_history_repo import (
    HistoryEvidenceError, JjcRankingHistoryRepo, detail_rosters,
    validate_replay_consistency, winning_sample,
)
from tests.test_jjc_ranking_history_repo import ANCHOR, Database, GID, SCOPE, document


def partial_document(match_id=1, stamp=19000, *, own=3, other=2, replay_indices=(0, 1, 2, 3, 4)):
    row = document(match_id, stamp)
    detail = row["data"]["detail"]
    detail["team1"]["players_info"] = detail["team1"]["players_info"][:own]
    detail["team2"]["players_info"] = detail["team2"]["players_info"][:other]
    players = row["data"]["replay"]["data"]["players"]
    row["data"]["replay"]["data"]["players"] = [players[i] for i in replay_indices]
    return row


def sample(row):
    return winning_sample(row, GID, SCOPE, SCOPE["season_start"], ANCHOR)


class PartialTargetSamples(unittest.TestCase):
    def test_partial_roster_sizes_can_supply_a_trusted_target_vote(self):
        for own, other, replay_indices in ((3, 2, (0, 1, 2, 3, 4)),
                (2, 3, (0, 1, 3, 4, 5)), (2, 3, tuple(range(6))),
                (3, 3, (0, 1, 2, 3, 4)), (1, 0, (0,))):
            with self.subTest(own=own, other=other, replay_count=len(replay_indices)):
                row = partial_document(own=own, other=other, replay_indices=replay_indices)
                original = copy.deepcopy(row)
                result = sample(row)
                self.assertEqual((result["match_id"], result["kungfu_id"]), (1, 10626))
                self.assertIs(result["roster_complete"], False)
                self.assertEqual(row, original)

    def test_target_in_second_team_can_vote(self):
        row = partial_document()
        detail = row["data"]["detail"]
        detail["team1"], detail["team2"] = detail["team2"], detail["team1"]
        result = sample(row)
        self.assertIs(result["roster_complete"], False)
        self.assertEqual(result["kungfu"], "灵素")

    def test_full_roster_flag_depends_on_row_counts_and_not_optional_fields(self):
        row = document()
        for player in row["data"]["replay"]["data"]["players"]:
            player.pop("role_id")
        result = sample(row)
        self.assertIs(result["roster_complete"], True)
        row["data"]["detail"].pop("basic_info")
        row["data"]["replay"]["data"]["pvp_type"] = 3
        self.assertIs(sample(row)["roster_complete"], True)

    def test_only_target_with_absent_opponent_team_or_won_can_vote(self):
        for absent_team in (False, True):
            row = partial_document(own=1, other=0, replay_indices=(0,))
            if absent_team:
                row["data"]["detail"].pop("team2")
            else:
                row["data"]["detail"]["team2"].pop("won")
            self.assertIs(sample(row)["roster_complete"], False)

    def test_explicit_mode_is_required_but_can_come_from_replay(self):
        row = partial_document(own=1, other=0, replay_indices=(0,))
        row["data"]["detail"].pop("basic_info")
        with self.assertRaisesRegex(HistoryEvidenceError, "^evidence_incomplete$"):
            sample(row)
        row["data"]["replay"]["data"]["pvp_type"] = 3
        self.assertIs(sample(row)["roster_complete"], False)

    def test_known_target_loss_is_excluded_without_requiring_its_kungfu(self):
        row = partial_document()
        detail = row["data"]["detail"]
        detail["team1"]["won"], detail["team2"]["won"] = False, True
        detail["team1"]["players_info"][0].pop("kungfu")
        detail["team1"]["players_info"][0].pop("kungfu_id")
        self.assertIsNone(sample(row))

    def test_target_loss_does_not_hide_conflicting_known_kungfu_ids(self):
        row = partial_document()
        detail = row["data"]["detail"]
        detail["team1"]["won"], detail["team2"]["won"] = False, True
        replay_player = row["data"]["replay"]["data"]["players"][0]
        replay_player["kungfu_id"] = 10003
        with self.assertRaisesRegex(HistoryEvidenceError, "^evidence_conflict$"):
            sample(row)
        # No directory lookup is required to prove a loss, and unavailable IDs
        # cannot be compared as if they identified a different known kungfu.
        replay_player["kungfu_id"] = 0
        self.assertIsNone(sample(row))
        replay_player.pop("kungfu_id")
        detail["team1"]["players_info"][0].pop("kungfu_id")
        self.assertIsNone(sample(row))

    def test_missing_target_rows_or_kungfu_never_supply_a_vote(self):
        def no_replay_target(row):
            row["data"]["replay"]["data"]["players"].pop(0)
        def no_detail_target(row):
            row["data"]["detail"]["team1"]["players_info"].pop(0)
        def no_target_gid(row):
            row["data"]["replay"]["data"]["players"][0].pop("global_role_id")
        def no_kungfu(row):
            row["data"]["detail"]["team1"]["players_info"][0].pop("kungfu")
        def no_kungfu_id(row):
            row["data"]["detail"]["team1"]["players_info"][0].pop("kungfu_id")
        def no_won(row):
            row["data"]["detail"]["team1"].pop("won")
        for mutate in (no_replay_target, no_detail_target, no_target_gid, no_kungfu, no_kungfu_id, no_won):
            with self.subTest(mutate=mutate.__name__):
                row = partial_document()
                mutate(row)
                with self.assertRaises(HistoryEvidenceError):
                    sample(row)

    def test_all_visible_identity_type_zone_team_and_kungfu_conflicts_still_reject(self):
        def duplicate_target(row):
            row["data"]["replay"]["data"]["players"][1]["global_role_id"] = GID
        def other_detail_role_id(row):
            row["data"]["detail"]["team1"]["players_info"][1]["role_id"] = "101"
        def wrong_global_id(row):
            row["data"]["detail"]["team1"]["players_info"][0]["global_id"] = str(int(GID) + 20)
        def wrong_zone(row):
            row["data"]["replay"]["data"]["players"][1]["zone"] = "双线区"
        def wrong_type(row):
            row["data"]["replay"]["data"]["pvp_type"] = 2
        def wrong_partition(row):
            for player, label in zip(row["data"]["replay"]["data"]["players"], (0, 0, 1, 0, 1)):
                player["team_id"] = label
        def team_alias_conflict(row):
            row["data"]["replay"]["data"]["players"][0].update(team=1, team_id=2)
        def wrong_kungfu(row):
            row["data"]["replay"]["data"]["players"][0]["kungfu_id"] = 10003
        for mutate in (duplicate_target, other_detail_role_id, wrong_global_id, wrong_zone,
                       wrong_type, wrong_partition, team_alias_conflict, wrong_kungfu):
            with self.subTest(mutate=mutate.__name__):
                row = partial_document()
                mutate(row)
                with self.assertRaisesRegex(HistoryEvidenceError, "^evidence_conflict$"):
                    sample(row)

    def test_partial_roster_does_not_hide_malformed_or_conflicting_non_target_rows(self):
        def duplicate_non_target_gid(row):
            players = row["data"]["replay"]["data"]["players"]
            players[2]["global_role_id"] = players[1]["global_role_id"]
        def malformed_local_id(row):
            row["data"]["replay"]["data"]["players"][1]["role_id"] = False
        def contradictory_gid_alias(row):
            row["data"]["replay"]["data"]["players"][1]["global_id"] = GID
        def malformed_roster(row):
            row["data"]["detail"]["team2"]["players_info"].append(None)
        def excess_roster(row):
            row["data"]["detail"]["team1"]["players_info"].append({})
        for mutate in (duplicate_non_target_gid, malformed_local_id, contradictory_gid_alias,
                       malformed_roster, excess_roster):
            with self.subTest(mutate=mutate.__name__):
                row = partial_document()
                mutate(row)
                with self.assertRaisesRegex(HistoryEvidenceError, "^evidence_conflict$"):
                    sample(row)

    def test_partial_target_global_join_supports_missing_local_ids_and_cross_server_reuse(self):
        row = partial_document()
        detail = row["data"]["detail"]
        replay = row["data"]["replay"]["data"]
        detail["team1"]["players_info"][0].update(global_id=GID, role_id="0")
        replay["players"][0]["role_id"] = 0
        self.assertIs(sample(row)["roster_complete"], False)
        detail["team1"]["players_info"][0]["role_id"] = "101"
        replay["players"][0]["role_id"] = 101
        detail["team1"]["players_info"][1].update(
            role_id="101", server="新服", role_name="旁观1·新服")
        replay["players"][1].update(role_id=101, role_name="旁观1·新服")
        self.assertEqual(sample(row)["kungfu_id"], 10626)

    def test_invalid_present_winner_types_and_both_wins_reject(self):
        for side in ("team1", "team2"):
            for invalid in (None, "false", "true", 0, 1):
                with self.subTest(side=side, invalid=invalid):
                    row = partial_document()
                    row["data"]["detail"][side]["won"] = invalid
                    with self.assertRaises(HistoryEvidenceError):
                        sample(row)
        row = partial_document()
        row["data"]["detail"]["team2"]["won"] = True
        with self.assertRaisesRegex(HistoryEvidenceError, "^evidence_conflict$"):
            sample(row)

    def test_mid_type_time_season_and_kungfu_zero_or_boolean_are_not_relaxed(self):
        cases = [(container, "match_id", value) for container in ("detail", "replay")
                 for value in (0, "0", False, True, 0.0, 2, "wrong")]
        cases += [("basic_info", "type", value) for value in (0, "0", False, True, 2)]
        cases += [("target", "kungfu_id", value) for value in (0, "0", False, True, 10003)]
        cases += [("detail", "match_time", value) for value in (0, False, ANCHOR + 1)]
        for container, field, value in cases:
            with self.subTest(container=container, field=field, value=value):
                row = partial_document()
                detail = row["data"]["detail"]
                destination = {"detail": detail, "replay": row["data"]["replay"]["data"],
                               "basic_info": detail["basic_info"], "target": detail["team1"]["players_info"][0]}[container]
                destination[field] = value
                with self.assertRaises(HistoryEvidenceError):
                    sample(row)
        row = partial_document()
        row["season_id"] = "another-season"
        with self.assertRaises(HistoryEvidenceError):
            sample(row)
        for invalid in (0, "0", False, True, "wrong"):
            row = partial_document()
            row["data"]["replay"]["data"]["players"][0]["kungfu_id"] = invalid
            with self.subTest(replay_kungfu_id=invalid):
                with self.assertRaises(HistoryEvidenceError):
                    sample(row)

    def test_strict_roster_helpers_remain_strict_for_identity_consumers(self):
        row = partial_document()
        with self.assertRaisesRegex(HistoryEvidenceError, "^evidence_incomplete$"):
            detail_rosters(row["data"]["detail"])
        with self.assertRaisesRegex(HistoryEvidenceError, "^evidence_incomplete$"):
            validate_replay_consistency(row["data"]["detail"], row["data"]["replay"]["data"])


class PartialTargetHistory(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_target_in_recent_prefix_does_not_use_eleventh_win(self):
        for missing in ("kungfu", "won", "detail_target", "replay_target"):
            with self.subTest(missing=missing):
                row = partial_document(30, 19900)
                row["data"]["detail"]["team1"]["players_info"][0]["global_id"] = GID
                if missing == "kungfu":
                    row["data"]["detail"]["team1"]["players_info"][0].pop("kungfu")
                elif missing == "won":
                    row["data"]["detail"]["team1"].pop("won")
                elif missing == "detail_target":
                    row["data"]["detail"]["team1"]["players_info"].pop(0)
                else:
                    row["data"]["replay"]["data"]["players"].pop(0)
                rows = [row] + [document(i, 19000 + i) for i in range(1, 15)]
                result = await JjcRankingHistoryRepo(db=Database(rows)).read_recent_wins(GID, SCOPE, ANCHOR)
                self.assertEqual(result["status"], "unknown")
                self.assertNotIn("samples", result)

    async def test_valid_partial_victories_keep_ten_sample_prefix_and_flags(self):
        rows = [partial_document(30, 19900)] + [document(i, 19000 + i) for i in range(1, 15)]
        result = await JjcRankingHistoryRepo(db=Database(rows)).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "ok")
        self.assertEqual([item["match_id"] for item in result["samples"]], [30] + list(range(14, 5, -1)))
        self.assertEqual([item["roster_complete"] for item in result["samples"]], [False] + [True] * 9)

    async def test_proven_partial_loss_is_excluded_before_ten_real_victories(self):
        row = partial_document(30, 19900)
        row["data"]["detail"]["team1"]["won"] = False
        row["data"]["detail"]["team2"]["won"] = True
        row["data"]["detail"]["team1"]["players_info"][0].pop("kungfu")
        rows = [row] + [document(i, 19000 + i) for i in range(1, 15)]
        result = await JjcRankingHistoryRepo(db=Database(rows)).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "ok")
        self.assertEqual([item["match_id"] for item in result["samples"]], list(range(14, 4, -1)))

    async def test_conflicting_partial_duplicate_is_not_an_extra_or_replaced_vote(self):
        row = partial_document(30, 19900)
        duplicate = copy.deepcopy(row)
        duplicate["_id"] = "conflicting-copy"
        duplicate["data"]["detail"]["team1"]["players_info"][0]["kungfu"] = "invalid-kungfu"
        rows = [row, duplicate] + [document(i, 19000 + i) for i in range(1, 15)]
        result = await JjcRankingHistoryRepo(db=Database(rows)).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result.get("reason"), "evidence_conflict")
        self.assertNotIn("samples", result)

    async def test_partial_observation_mutation_between_both_reads_is_unknown(self):
        db = Database([partial_document()])
        def mutate(call, rows):
            if call in (5, 13):
                rows[0]["data"]["detail"]["team2"]["players_info"][0]["person_name"] = "fixture-{}".format(call)
        db.jjc_match_detail.on_find = mutate
        result = await JjcRankingHistoryRepo(db=db).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result.get("reason"), "history_changed")

    async def test_persistence_preserves_five_real_rows_without_synthesizing_sixth(self):
        row = partial_document()
        collection = SimpleNamespace(update_one=AsyncMock())
        repo = JjcInspectRepo(db=SimpleNamespace(jjc_match_detail=collection))
        before = copy.deepcopy(row)
        self.assertIs(await repo.save_match_detail(row["match_id"], row), True)
        stored = collection.update_one.await_args.args[1]["$set"]["data"]
        self.assertEqual(stored, before["data"])
        self.assertEqual([len(stored["detail"][key]["players_info"]) for key in ("team1", "team2")], [3, 2])
        self.assertEqual(len(stored["replay"]["data"]["players"]), 5)
        self.assertEqual(row, before)
        fact = build_match_fact(row["match_id"], {"data": stored}, 1)
        self.assertIs(fact["active"], False)
        self.assertEqual(fact["invalid_reason"], "invalid_team_structure")


if __name__ == "__main__":
    unittest.main()
