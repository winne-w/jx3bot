"""Authoritative history reads never infer membership from current names."""
import copy
import asyncio
import unittest

from src.storage.mongo_repos.jjc_ranking_history_repo import JjcRankingHistoryRepo


SCOPE = {"season_id": "fixture-season", "season_start": 1000,
         "pvp_type": 3, "algorithm_version": 1}
ANCHOR = 20000
GID = "100000000000001"


def document(match_id=1, stamp=19000, name="旧名", rid=101, gid=GID,
             won=True, kungfu="lingsu", kungfu_id=10626):
    players = []
    replay = []
    for index in range(6):
        local_gid = gid if index == 0 else str(200000000000000 + index)
        display = name + "·旧服" if index == 0 else "旁观{}·旧服".format(index)
        players.append({"server": "旧服", "zone": "电信区", "role_name": display,
                        "role_id": "", "kungfu": kungfu,
                        "kungfu_id": kungfu_id})
        replay.append({"global_role_id": local_gid, "role_id": rid + index,
                       "role_name": display, "kungfu_id": kungfu_id})
    return {"_id": "doc-{:06d}".format(match_id), "match_id": match_id,
            "data": {"detail": {"match_id": match_id, "match_time": stamp,
                "basic_info": {"type": 3},
                "team1": {"won": won, "players_info": players[:3]},
                "team2": {"won": not won if type(won) is bool else False,
                          "players_info": players[3:]}},
                "replay": {"code": 0, "data": {"match_id": match_id,
                                               "players": replay}}}}


def values_at(value, parts):
    if not parts:
        return [value]
    if isinstance(value, list):
        return [result for item in value for result in values_at(item, parts)]
    if not isinstance(value, dict) or parts[0] not in value:
        return []
    return values_at(value[parts[0]], parts[1:])


def matches(doc, query):
    for key, expected in query.items():
        if key == "$or":
            if not any(matches(doc, item) for item in expected):
                return False
            continue
        if key == "$and":
            if not all(matches(doc, item) for item in expected):
                return False
            continue
        values = values_at(doc, key.split("."))
        if isinstance(expected, dict):
            if "$in" in expected and not any(v in expected["$in"] for v in values):
                return False
            if "$gte" in expected and not any(type(v) in (int, float) and v >= expected["$gte"] for v in values):
                return False
            if "$lte" in expected and not any(type(v) in (int, float) and v <= expected["$lte"] for v in values):
                return False
        elif expected not in values:
            return False
    return True


class Cursor:
    def __init__(self, rows):
        self.rows = copy.deepcopy(rows)
        self.closed = False

    def sort(self, spec):
        for key, direction in reversed(spec):
            self.rows.sort(key=lambda row: values_at(row, key.split("."))[0],
                           reverse=direction < 0)
        return self

    def max_time_ms(self, value):
        return self

    def batch_size(self, value):
        return self

    def limit(self, value):
        self.rows = self.rows[:value]
        return self

    def __aiter__(self):
        self.iterator = iter(self.rows)
        return self

    async def __anext__(self):
        try:
            return next(self.iterator)
        except StopIteration:
            raise StopAsyncIteration

    async def close(self):
        self.closed = True


class Collection:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []
        self.cursors = []
        self.on_find = None

    def find(self, query, projection=None):
        self.calls.append(copy.deepcopy(query))
        if self.on_find:
            self.on_find(len(self.calls), self.rows)
        cursor = Cursor([row for row in self.rows if matches(row, query)])
        self.cursors.append(cursor)
        return cursor


class Database:
    def __init__(self, rows):
        self.jjc_match_detail = Collection(rows)


class HistoryReadTests(unittest.IsolatedAsyncioTestCase):
    async def test_reads_replay_when_raw_detail_has_no_ids(self):
        db = Database([document()])
        result = await JjcRankingHistoryRepo(db=db).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["samples"][0]["kungfu"], "灵素")
        self.assertEqual(result["samples"][0]["match_id"], 1)
        self.assertEqual(len(db.jjc_match_detail.calls), 8)
        self.assertTrue(all(c.closed for c in db.jjc_match_detail.cursors))

    async def test_source_is_master_not_missing_participant_projection(self):
        result = await JjcRankingHistoryRepo(db=Database([document()])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(len(result["samples"]), 1)

    async def test_history_rename_and_transfer_do_not_filter_current_locator(self):
        rows = [document(1, 19000, "旧名", 100), document(2, 19500, "新名", 900)]
        result = await JjcRankingHistoryRepo(db=Database(rows)).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual([s["match_id"] for s in result["samples"]], [2, 1])

    async def test_same_match_in_three_streams_is_not_three_votes(self):
        row = document()
        row["data"]["detail"]["team1"]["players_info"][0]["global_id"] = GID
        result = await JjcRankingHistoryRepo(db=Database([row])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(len(result["samples"]), 1)

    async def test_string_false_is_rejected_not_counted_as_victory(self):
        result = await JjcRankingHistoryRepo(db=Database([document(won="false")])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_loss_is_excluded(self):
        result = await JjcRankingHistoryRepo(db=Database([document(won=False)])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["samples"], [])

    async def test_other_detail_row_owns_replay_role_id(self):
        row = document()
        row["data"]["detail"]["team1"]["players_info"][1]["role_id"] = "101"
        result = await JjcRankingHistoryRepo(db=Database([row])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_wrong_kungfu_id_is_not_silently_dropped(self):
        result = await JjcRankingHistoryRepo(db=Database([document(kungfu_id=10003)])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_same_match_conflicting_copies_are_rejected(self):
        a = document()
        b = document(won=False)
        b["_id"] = "other-copy"
        result = await JjcRankingHistoryRepo(db=Database([a, b])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_future_and_previous_season_matches_are_not_samples(self):
        rows = [document(1, 500), document(2, ANCHOR + 1), document(3)]
        result = await JjcRankingHistoryRepo(db=Database(rows)).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual([x["match_id"] for x in result["samples"]], [3])

    async def test_selects_recent_ten_and_observes_new_insert_between_passes(self):
        db = Database([document(i, 19000 + i) for i in range(1, 12)])
        def change(call, rows):
            if call in (5, 13):
                rows.append(document(100 + call, 19900 + call))
        db.jjc_match_detail.on_find = change
        result = await JjcRankingHistoryRepo(db=db).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "history_changed")

    async def test_identity_observation_keeps_all_candidates_and_detects_change(self):
        db = Database([document()])
        def change(call, rows):
            if call in (2, 4):
                rows.append(document(call, 19000 + call, gid=str(int(GID) + call)))
        db.jjc_match_detail.on_find = change
        result = await JjcRankingHistoryRepo(db=db).read_identity_candidates(
            {"role_id": "101"}, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "identity_evidence_changed")

    async def test_recent_prefix_stops_after_every_stream_passes_tenth_win(self):
        rows = [document(i, 18000 + i) for i in range(1, 25)]
        # Invalid ancient data outside the completed recent prefix is irrelevant.
        rows.append(document(100, 17000, won="false"))
        result = await JjcRankingHistoryRepo(db=Database(rows)).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual([x["match_id"] for x in result["samples"]], list(range(24, 14, -1)))

    async def test_conflicting_duplicate_outside_time_window_is_not_hidden(self):
        first, older = document(10), document(10, stamp=500, won=False)
        older["_id"] = "old-copy"
        result = await JjcRankingHistoryRepo(db=Database([first, older])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_candidate_limit_is_not_partial_success(self):
        rows = [document(i, 18000 + i) for i in range(1, 8)]
        result = await JjcRankingHistoryRepo(db=Database(rows), max_candidates=3).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "history_scan_incomplete")

    async def test_byte_limit_is_not_partial_success(self):
        result = await JjcRankingHistoryRepo(db=Database([document()]), max_bytes=1).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "history_scan_incomplete")

    async def test_exact_identity_candidate_limit_does_not_prove_exhaustion(self):
        result = await JjcRankingHistoryRepo(db=Database([document()]), max_identity_candidates=1).read_identity_candidates(
            {"role_id": "101"}, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "candidate_scan_incomplete")

    async def test_invalid_order_type_is_not_sorted_as_a_number(self):
        row = document()
        row["match_id"] = "1"
        result = await JjcRankingHistoryRepo(db=Database([row])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "source_order_invalid")

    async def test_boolean_scope_type_is_rejected(self):
        result = await JjcRankingHistoryRepo(db=Database([])).read_recent_wins(
            GID, dict(SCOPE, pvp_type=True), ANCHOR)
        self.assertEqual(result["reason"], "invalid_history_scope")

    async def test_failure_constructing_later_cursor_closes_earlier_cursor(self):
        db = Database([document()])
        def fail_second(call, rows):
            if call == 2:
                raise RuntimeError("fixture read failure")
        db.jjc_match_detail.on_find = fail_second
        result = await JjcRankingHistoryRepo(db=db).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "local_history_read_failed")
        self.assertTrue(db.jjc_match_detail.cursors[0].closed)

    async def test_cancellation_propagates_and_closes_cursors(self):
        db = Database([document()])
        started = asyncio.Event()
        original = Cursor.__anext__
        async def block(cursor):
            started.set()
            await asyncio.Event().wait()
            return await original(cursor)
        from unittest.mock import patch
        with patch.object(Cursor, "__anext__", block):
            task = asyncio.create_task(JjcRankingHistoryRepo(db=db).read_recent_wins(GID, SCOPE, ANCHOR))
            await started.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertTrue(all(c.closed for c in db.jjc_match_detail.cursors))

    async def test_explicit_replay_type_contradicts_3v3_detail(self):
        for field, value in (("pvp_type", 2), ("match_type", 5), ("pvp_type", True)):
            with self.subTest(field=field, value=value):
                row = document()
                row["data"]["replay"]["data"][field] = value
                result = await JjcRankingHistoryRepo(db=Database([row])).read_recent_wins(GID, SCOPE, ANCHOR)
                self.assertEqual(result["reason"], "evidence_conflict")

    async def test_duplicate_non_target_replay_global_id_is_rejected(self):
        row = document()
        players = row["data"]["replay"]["data"]["players"]
        players[2]["global_role_id"] = players[1]["global_role_id"]
        result = await JjcRankingHistoryRepo(db=Database([row])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_replay_team_aliases_cannot_disagree(self):
        row = document()
        players = row["data"]["replay"]["data"]["players"]
        for index, player in enumerate(players):
            player["team"] = 1 if index < 3 else 2
            player["team_id"] = player["team"]
        players[0]["teamId"] = 2
        result = await JjcRankingHistoryRepo(db=Database([row])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_three_by_three_replay_partition_must_match_detail(self):
        row = document()
        players = row["data"]["replay"]["data"]["players"]
        for player, label in zip(players, ("blue", "blue", "red", "blue", "red", "red")):
            player["team"] = label
        result = await JjcRankingHistoryRepo(db=Database([row])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_replay_partial_team_labels_are_not_complete_partition(self):
        row = document()
        row["data"]["replay"]["data"]["players"][0]["team_id"] = 1
        result = await JjcRankingHistoryRepo(db=Database([row])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_valid_replay_team_numbering_may_be_reversed(self):
        row = document()
        players = row["data"]["replay"]["data"]["players"]
        for index, player in enumerate(players):
            player["team"] = 2 if index < 3 else 1
            player["team_id"] = str(player["team"])
        result = await JjcRankingHistoryRepo(db=Database([row])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(result["samples"]), 1)

    async def test_shared_descriptive_team_name_is_not_a_side_declaration(self):
        row = document()
        for player in row["data"]["replay"]["data"]["players"]:
            player["team"] = "回放阵容队"
        result = await JjcRankingHistoryRepo(db=Database([row])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual("ok", result["status"])
        self.assertEqual(1, len(result["samples"]))

    async def test_one_numeric_side_for_all_players_is_still_a_conflict(self):
        row = document()
        for player in row["data"]["replay"]["data"]["players"]:
            player["team"] = "1"
        result = await JjcRankingHistoryRepo(db=Database([row])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual("evidence_conflict", result["reason"])

    async def test_absent_optional_replay_type_and_team_fields_remain_valid(self):
        row = document()
        replay = row["data"]["replay"]["data"]
        for key in ("pvp_type", "match_type"):
            replay.pop(key, None)
        for player in replay["players"]:
            for key in ("team", "team_id", "teamId"):
                player.pop(key, None)
        result = await JjcRankingHistoryRepo(db=Database([row])).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "ok")

    async def test_valid_target_in_partial_detail_counts_in_recent_prefix(self):
        partial = document(30, stamp=19900)
        partial["data"]["detail"]["team2"]["players_info"].pop()
        rows = [partial] + [document(i, stamp=19000 + i) for i in range(1, 15)]
        result = await JjcRankingHistoryRepo(db=Database(rows)).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "ok")
        self.assertEqual([row["match_id"] for row in result["samples"]], [30] + list(range(14, 5, -1)))
        self.assertIs(result["samples"][0]["roster_complete"], False)

    async def test_partial_detail_mutation_remains_in_identity_observation_fingerprint(self):
        partial = document(2, stamp=19500)
        partial["data"]["detail"]["team2"]["players_info"].pop()
        db = Database([partial, document()])
        def mutate(call, rows):
            if call in (2, 4):
                rows[0]["data"]["detail"]["team1"]["players_info"][0]["role_name"] += "变"
        db.jjc_match_detail.on_find = mutate
        result = await JjcRankingHistoryRepo(db=db).read_identity_candidates(
            {"role_id": "101"}, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "identity_evidence_changed")

    async def test_valid_target_in_partial_replay_counts_in_recent_prefix(self):
        partial = document(30, stamp=19900)
        partial["data"]["replay"]["data"]["players"].pop()
        rows = [partial] + [document(i, stamp=19000 + i) for i in range(1, 15)]
        result = await JjcRankingHistoryRepo(db=Database(rows)).read_recent_wins(GID, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "ok")
        self.assertEqual([row["match_id"] for row in result["samples"]], [30] + list(range(14, 5, -1)))
        self.assertIs(result["samples"][0]["roster_complete"], False)

    async def test_partial_replay_mutation_remains_in_identity_observation_fingerprint(self):
        partial = document(2, stamp=19500)
        partial["data"]["replay"]["data"]["players"].pop()
        db = Database([partial, document()])
        def mutate(call, rows):
            if call in (2, 4):
                rows[0]["data"]["replay"]["data"]["players"][0]["global_role_id"] += "1"
        db.jjc_match_detail.on_find = mutate
        result = await JjcRankingHistoryRepo(db=db).read_identity_candidates(
            {"role_id": "101"}, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "identity_evidence_changed")

    async def test_complete_match_rejects_unrelated_visible_strong_id_corruption(self):
        def duplicate_gid(detail, replay):
            detail["team1"]["players_info"][1]["global_id"] = "200000000000001"
            detail["team2"]["players_info"][0]["global_id"] = "200000000000001"
        def malformed_role_id(detail, replay):
            replay["players"][3]["role_id"] = "SK01-WRONG-NAMESPACE"
        def duplicate_role_id(detail, replay):
            replay["players"][3]["role_id"] = replay["players"][4]["role_id"]
        for mutate in (duplicate_gid, malformed_role_id, duplicate_role_id):
            with self.subTest(mutate=mutate.__name__):
                row = document()
                mutate(row["data"]["detail"], row["data"]["replay"]["data"])
                result = await JjcRankingHistoryRepo(db=Database([row])).read_recent_wins(GID, SCOPE, ANCHOR)
                self.assertEqual(result["reason"], "evidence_conflict")

    async def test_non_target_zero_role_id_sentinel_preserves_numeric_global_sample(self):
        for sentinel in (0, "0"):
            with self.subTest(sentinel=sentinel):
                row = document()
                row["data"]["replay"]["data"]["players"][1]["role_id"] = sentinel
                result = await JjcRankingHistoryRepo(db=Database([row])).read_recent_wins(GID, SCOPE, ANCHOR)
                self.assertEqual(result["status"], "ok")
                self.assertEqual(len(result["samples"]), 1)

    async def test_zero_match_metadata_is_not_relaxed_for_strict_victory_sample(self):
        for container in ("detail", "replay"):
            for sentinel in (0, "0"):
                with self.subTest(container=container, sentinel=sentinel):
                    row = document(30, stamp=19900)
                    metadata = row["data"]["detail"] if container == "detail" else row["data"]["replay"]["data"]
                    metadata["match_id"] = sentinel
                    rows = [row] + [document(i, stamp=19000 + i) for i in range(1, 15)]
                    result = await JjcRankingHistoryRepo(db=Database(rows)).read_recent_wins(GID, SCOPE, ANCHOR)
                    self.assertEqual(result["reason"], "evidence_conflict")
                    self.assertNotIn("samples", result)

    def test_missing_rows_are_incomplete_but_malformed_or_excess_rows_conflict(self):
        from src.storage.mongo_repos.jjc_ranking_history_repo import detail_rosters, HistoryEvidenceError
        partial = document()["data"]["detail"]
        partial["team2"]["players_info"].pop()
        with self.assertRaisesRegex(HistoryEvidenceError, "^evidence_incomplete$"):
            detail_rosters(partial)
        for malformed in ("not a roster", [None], document()["data"]["detail"]["team1"]["players_info"] * 2):
            detail = document()["data"]["detail"]
            detail["team2"]["players_info"] = malformed
            with self.subTest(malformed=type(malformed).__name__):
                with self.assertRaisesRegex(HistoryEvidenceError, "^evidence_conflict$"):
                    detail_rosters(detail)


if __name__ == "__main__":
    unittest.main()
