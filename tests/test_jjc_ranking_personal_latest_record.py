"""Latest personal match witnesses source ownership; wins alone decide kungfu.

These tests cover the V4 private proof contract independently of its runtime
implementation. Synthetic records reproduce a losing 2579-point head followed
by a 2590-point first win, including a missing original role ID/account.
"""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from bson import BSON, ObjectId

from src.domain.jjc_personal_history import (
    digest, personal_binding_revision, ranking_personal_provenance,
    requires_personal_head, source_member, validate_personal_head,
    validate_personal_member,
)
from src.services.jx3.jjc_ranking_display import public_display_member
from src.services.jx3.jjc_ranking_equipment import (
    aggregate_equipment_view, public_equipment_view,
)
from src.services.jx3.jjc_ranking_personal_history import RankingPersonalHistoryService
from src.services.jx3.jjc_ranking_snapshot_repair import (
    build_repaired_snapshot, _summary_statistics,
)
from src.utils.jjc_equipment_schema import ranking_member_revision, validate_equipment_view
from tests.test_jjc_ranking_personal_history import (
    ANCHOR, NOW, SCOPE, make_personal_member, member, raw_row, unknown_packet,
)


def strict_source(rank=1, *, accountless=True, missing_id=True):
    raw = raw_row()
    raw.update(rankNum=rank, score=2579)
    if accountless:
        raw["personId"] = ""
        raw["personInfo"]["person"]["id"] = ""
    if missing_id:
        raw["personInfo"]["gameRoleId"] = None
    original = dict(member(), rank=rank, score=2579,
                    game_role_id=raw["personInfo"]["gameRoleId"])
    return original, ranking_personal_provenance(raw, 48), raw


def latest_loss_history():
    wins = [{"match_id": 100-index, "start_time": ANCHOR-100-index,
             "won": True, "kungfu": "youluo", "pvp_type": 3,
             "server": "旧服", "zone": "电信区", "total_mmr": 2590-index}
            for index in range(10)]
    head = {"match_id": 101, "start_time": ANCHOR-50,
            "won": False, "kungfu": "bingxin", "pvp_type": 3,
            "server": "旧服", "zone": "电信区", "total_mmr": 2579}
    return [head] + wins


def normalized_record(row):
    ids = {"bingxin": 10081, "youluo": 10821}
    return {"match_id": row["match_id"], "match_time": row["start_time"],
            "kungfu_id": ids[row["kungfu"]], "server": row["server"],
            "zone": row["zone"], "total_mmr": row["total_mmr"], "won": row["won"]}


def v2_member(rank=1):
    original, provenance, _ = strict_source(rank)
    history = latest_loss_history()
    head, latest = normalized_record(history[0]), normalized_record(history[1])
    row = source_member(original)
    packet = unknown_packet(latest)
    packet["missing_reasons"] = {"weapon": "personal_weapon_account_missing"}
    evidence = {"algorithm": "personal_recent_wins_v1", "algorithm_version": 1,
        "scope": deepcopy(SCOPE), "window_start": SCOPE["season_start"], "window_end": ANCHOR,
        "match_ids": [item["match_id"] for item in history[1:]],
        "sample_count": 10, "winning_count": 10, "observed_at": latest["match_time"],
        "observed_from": NOW, "observed_to": NOW, "evaluated_at": NOW,
        "fingerprint": "a" * 64}
    row.update(found=True, kungfu="幽罗引", kungfu_id=10821, lane="dps",
        kungfu_source="ranking_personal_history", kungfu_selected_source="ranking_personal_history",
        kungfu_freshness="personal_history", kungfu_acquisition="history",
        kungfu_verified_at=None, kungfu_publish_version=None, classification_metadata_version=1,
        local_win_packet=packet, kungfu_history_evidence=evidence,
        ranking_personal_history_evidence={"schema_version": 2, "source": "ranking_personal_history",
            "read_only": True, "scope": deepcopy(SCOPE), "anchor": ANCHOR,
            "provenance": provenance, "source_member": source_member(original),
            "observed_from": NOW, "observed_to": NOW, "evaluated_at": NOW,
            "fingerprint": "a" * 64, "latest_record": head, "latest_win": latest,
            "packet_digest": digest(packet)})
    return row


class LatestRecordDomainTests(unittest.TestCase):
    def test_strict_predicate_covers_each_uncertainty_without_upgrading_normal_v1(self):
        original, provenance, _ = strict_source(accountless=False, missing_id=False)
        self.assertFalse(requires_personal_head(source_member(original), provenance))
        no_account = deepcopy(provenance); no_account["person_id"] = None
        self.assertTrue(requires_personal_head(source_member(original), no_account))
        no_id = source_member(original); no_id["game_role_id"] = None
        self.assertTrue(requires_personal_head(no_id, provenance))
        other_server = source_member(original); other_server["server"] = "冻结旧服"
        self.assertTrue(requires_personal_head(other_server, provenance))

    def test_losing_head_can_differ_from_vote_kungfu_and_first_win_score(self):
        row = v2_member()
        proof = row["ranking_personal_history_evidence"]
        validate_personal_head(proof["latest_record"], proof["latest_win"], proof["source_member"], SCOPE, ANCHOR)
        validate_personal_member(row, SCOPE, NOW)
        self.assertEqual(proof["latest_record"]["total_mmr"], 2579)
        self.assertEqual(proof["latest_win"]["total_mmr"], 2590)
        self.assertNotEqual(proof["latest_record"]["kungfu_id"], row["kungfu_id"])
        self.assertEqual(row["kungfu_history_evidence"]["winning_count"], 10)

    def test_winning_head_requires_the_entire_latest_win_record(self):
        row = v2_member(); proof = row["ranking_personal_history_evidence"]
        latest = deepcopy(proof["latest_win"]); latest["total_mmr"] = row["score"]
        validate_personal_head(deepcopy(latest), latest, proof["source_member"], SCOPE, ANCHOR)
        for key, value in (("kungfu_id", 10081), ("match_time", latest["match_time"]+1),
                           ("match_id", latest["match_id"]+1), ("server", "其他服"),
                           ("zone", "其他区"), ("total_mmr", latest["total_mmr"]+1)):
            changed = deepcopy(latest); changed[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_personal_head(changed, latest, proof["source_member"], SCOPE, ANCHOR)

    def test_head_and_win_reject_record_shape_and_scalar_type_confusion(self):
        row = v2_member(); proof = row["ranking_personal_history_evidence"]
        changes = (("match_id", True), ("match_id", "101"), ("match_id", 101.0), ("match_id", 0),
            ("kungfu_id", True), ("kungfu_id", "10821"), ("kungfu_id", 999999),
            ("won", 1), ("won", "false"), ("match_time", True), ("match_time", float("nan")),
            ("match_time", float("inf")), ("total_mmr", True), ("total_mmr", "2579"),
            ("total_mmr", 2579.0), ("total_mmr", -1), ("total_mmr", 1000001),
            ("server", ""), ("zone", " 电信区"))
        for side in ("latest_record", "latest_win"):
            for key, value in changes:
                p = deepcopy(proof); p[side][key] = value
                with self.subTest(side=side, key=key, value=value), self.assertRaises(ValueError):
                    validate_personal_head(p["latest_record"], p["latest_win"], p["source_member"], SCOPE, ANCHOR)
            for malformed in (dict(proof[side], extra="untrusted"),
                              {key: value for key, value in proof[side].items() if key != "won"}):
                p = deepcopy(proof); p[side] = malformed
                with self.subTest(side=side, malformed=malformed), self.assertRaises(ValueError):
                    validate_personal_head(p["latest_record"], p["latest_win"], p["source_member"], SCOPE, ANCHOR)

    def test_original_tuple_window_and_temporal_order_are_rechecked(self):
        proof = v2_member()["ranking_personal_history_evidence"]
        for field, value in (("server", "其他服"), ("zone", "其他区"), ("total_mmr", 2580),
                             ("match_time", ANCHOR+1), ("match_time", SCOPE["season_start"]-1)):
            p = deepcopy(proof); p["latest_record"][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                validate_personal_head(p["latest_record"], p["latest_win"], p["source_member"], SCOPE, ANCHOR)
        for value in (ANCHOR+1, SCOPE["season_start"]-1, proof["latest_record"]["match_time"]+1):
            p = deepcopy(proof); p["latest_win"]["match_time"] = value
            with self.subTest(win_time=value), self.assertRaises(ValueError):
                validate_personal_head(p["latest_record"], p["latest_win"], p["source_member"], SCOPE, ANCHOR)

    def test_reader_enforces_exact_v1_v2_field_sets_and_version_types(self):
        validate_personal_member(v2_member(), SCOPE, NOW)
        for version in (True, False, 0, 3, "2", 2.0):
            row = v2_member(); row["ranking_personal_history_evidence"]["schema_version"] = version
            with self.subTest(version=version), self.assertRaises(ValueError):
                validate_personal_member(row, SCOPE, NOW)
        row = v2_member(); row["ranking_personal_history_evidence"].pop("latest_record")
        with self.assertRaises(ValueError): validate_personal_member(row, SCOPE, NOW)
        row = make_personal_member()
        row["ranking_personal_history_evidence"]["latest_record"] = deepcopy(row["ranking_personal_history_evidence"]["latest_win"])
        with self.assertRaises(ValueError): validate_personal_member(row, SCOPE, NOW)
        row = v2_member(); row["ranking_personal_history_evidence"]["extra"] = "not-v2"
        with self.assertRaises(ValueError): validate_personal_member(row, SCOPE, NOW)

    def test_losing_head_id_cannot_collide_with_any_vote_including_the_last(self):
        for vote in v2_member()["kungfu_history_evidence"]["match_ids"]:
            row = v2_member(); row["ranking_personal_history_evidence"]["latest_record"]["match_id"] = vote
            with self.subTest(vote=vote), self.assertRaises(ValueError):
                validate_personal_member(row, SCOPE, NOW)

    def test_v1_frozen_fixture_and_binding_digest_contract_remain_unchanged(self):
        row = make_personal_member(); before = deepcopy(row)
        validate_personal_member(row, SCOPE, NOW)
        self.assertEqual(row["ranking_personal_history_evidence"]["schema_version"], 1)
        self.assertNotIn("latest_record", row["ranking_personal_history_evidence"])
        # Independent old hash input, without calling the new strict/head helpers.
        legacy = {"scope": deepcopy(SCOPE), "member": {key: before[key] for key in
            ("rank", "score", "name", "server", "zone", "game_role_id")},
            "kungfu_id": before["kungfu_id"], "kungfu": before["kungfu"],
            "proof": before["ranking_personal_history_evidence"],
            "history": before["kungfu_history_evidence"], "packet": before["local_win_packet"]}
        self.assertEqual(personal_binding_revision(row, SCOPE), digest(legacy))
        self.assertEqual(BSON.encode(row), BSON.encode(before))


class LatestRecordServiceTests(unittest.IsolatedAsyncioTestCase):
    def service(self, rows=None, *, weapon_reader=None):
        rows = latest_loss_history() if rows is None else rows
        request = AsyncMock(return_value={"code": 0, "data": deepcopy(rows)})
        repo = SimpleNamespace(read_self_weapon=AsyncMock(side_effect=
            weapon_reader or AssertionError("accountless source must not read weapons")))
        return RankingPersonalHistoryService(repo, request, clock=lambda: NOW), request, repo

    async def test_real_missing_id_accountless_shape_accepts_2579_loss_and_2590_win(self):
        original, provenance, _ = strict_source(989)
        service, request, repo = self.service()
        result = await service.resolve(original, provenance, SCOPE, ANCHOR)
        self.assertTrue(result["found"], result.get("reason"))
        self.assertEqual((result["kungfu"], result["kungfu_id"]), ("幽罗引", 10821))
        proof = result["ranking_personal_history_evidence"]
        self.assertEqual(proof["schema_version"], 2)
        self.assertIs(proof["latest_record"]["won"], False)
        self.assertEqual(proof["latest_record"]["total_mmr"], 2579)
        self.assertEqual(proof["latest_win"]["total_mmr"], 2590)
        self.assertEqual(result["kungfu_history_evidence"]["sample_count"], 10)
        self.assertEqual(result["kungfu_history_evidence"]["winning_count"], 10)
        self.assertNotIn(proof["latest_record"]["match_id"], result["kungfu_history_evidence"]["match_ids"])
        self.assertIsNone(result["game_role_id"])
        self.assertEqual(request.await_count, 2)
        repo.read_self_weapon.assert_not_awaited()
        self.assertEqual(result["local_win_packet"]["match_id"], proof["latest_win"]["match_id"])
        self.assertEqual(result["local_win_packet"]["equipment_state"], "unknown")
        self.assertEqual(result["local_win_packet"]["teammates"], [])
        self.assertFalse(result["weapon_checked"])
        for key in ("global_id", "global_role_id", "identity_id", "display_identity_id", "display_locator"):
            self.assertIn(result.get(key), (None, ""))
        validate_personal_member(result, SCOPE, NOW)

    async def test_same_second_uses_match_id_order_and_rejects_reverse_order(self):
        original, provenance, _ = strict_source()
        rows = latest_loss_history(); rows[0]["start_time"] = rows[1]["start_time"]
        service, _, repo = self.service(rows)
        result = await service.resolve(original, provenance, SCOPE, ANCHOR)
        self.assertTrue(result["found"], result.get("reason"))
        proof = result["ranking_personal_history_evidence"]
        validate_personal_head(proof["latest_record"], proof["latest_win"], proof["source_member"], SCOPE, ANCHOR)
        for head_id in (rows[1]["match_id"], rows[1]["match_id"]-1):
            changed = deepcopy(proof); changed["latest_record"]["match_id"] = head_id
            with self.subTest(head_id=head_id), self.assertRaises(ValueError):
                validate_personal_head(changed["latest_record"], changed["latest_win"], changed["source_member"], SCOPE, ANCHOR)
        repo.read_self_weapon.assert_not_awaited()

    async def test_head_change_between_reads_fails_even_when_all_wins_are_identical(self):
        original, provenance, _ = strict_source()
        first, second = latest_loss_history(), latest_loss_history()
        second[0]["kungfu"] = "zixia"
        service, request, repo = self.service()
        request.side_effect = [{"code": 0, "data": first}, {"code": 0, "data": second}]
        result = await service.resolve(original, provenance, SCOPE, ANCHOR)
        self.assertFalse(result["found"])
        self.assertEqual(result["reason"], "personal_history_changed")
        self.assertEqual(request.await_count, 2)
        repo.read_self_weapon.assert_not_awaited()

    async def test_future_rows_are_skipped_and_head_is_from_the_same_second_prefix(self):
        original, provenance, _ = strict_source()
        rows = latest_loss_history()
        future = dict(rows[0], match_id=1000, start_time=ANCHOR+1, server="未来服", total_mmr=1)
        service, request, repo = self.service([future]+rows)
        result = await service.resolve(original, provenance, SCOPE, ANCHOR)
        self.assertTrue(result["found"], result.get("reason"))
        self.assertEqual(result["ranking_personal_history_evidence"]["latest_record"], normalized_record(rows[0]))
        self.assertEqual(request.await_count, 2, "must not make a separate latest-head request")
        repo.read_self_weapon.assert_not_awaited()

    async def test_normal_source_writes_v1_and_strict_winning_head_writes_v2(self):
        async def weapon(provenance, latest, scope, anchor):
            return {"status": "unknown", "fingerprint": "stable-weapon", "packet": unknown_packet(latest)}
        original, provenance, _ = strict_source(accountless=False, missing_id=False)
        service, _, repo = self.service(weapon_reader=weapon)
        normal = await service.resolve(original, provenance, SCOPE, ANCHOR)
        self.assertTrue(normal["found"], normal.get("reason"))
        self.assertEqual(normal["ranking_personal_history_evidence"]["schema_version"], 1)
        self.assertNotIn("latest_record", normal["ranking_personal_history_evidence"])
        self.assertEqual(repo.read_self_weapon.await_count, 2)
        rows = latest_loss_history(); rows[0].update(won=True, kungfu="youluo")
        original, provenance, _ = strict_source()
        service, _, repo = self.service(rows)
        strict = await service.resolve(original, provenance, SCOPE, ANCHOR)
        self.assertTrue(strict["found"], strict.get("reason"))
        proof = strict["ranking_personal_history_evidence"]
        self.assertEqual(proof["schema_version"], 2)
        self.assertEqual(proof["latest_record"], proof["latest_win"])
        repo.read_self_weapon.assert_not_awaited()

    async def test_account_present_weapon_join_uses_first_win_not_latest_loss(self):
        calls = []
        async def weapon(provenance, latest, scope, anchor):
            calls.append(deepcopy(latest))
            return {"status": "unknown", "fingerprint": "stable-weapon", "packet": unknown_packet(latest)}
        original, provenance, _ = strict_source(accountless=False, missing_id=True)
        service, request, repo = self.service(weapon_reader=weapon)
        result = await service.resolve(original, provenance, SCOPE, ANCHOR)
        self.assertTrue(result["found"], result.get("reason"))
        self.assertEqual(request.await_count, 2)
        self.assertEqual(repo.read_self_weapon.await_count, 2)
        self.assertEqual(calls, [normalized_record(latest_loss_history()[1])]*2)
        self.assertEqual(result["local_win_packet"]["match_id"], calls[0]["match_id"])
        self.assertEqual(calls[0]["total_mmr"], 2590)
        self.assertNotEqual(calls[0]["total_mmr"], result["score"])

    async def test_service_to_actual_snapshot_builder_and_public_projection_are_bound_private(self):
        original_member, provenance, raw = strict_source(989)
        service, request, repo = self.service()
        result = await service.resolve(original_member, provenance, SCOPE, ANCHOR)
        self.assertTrue(result["found"], result.get("reason"))
        result["lane"] = "dps"
        members = []
        for rank in range(1, 1001):
            if rank == 989:
                row = dict(original_member, role_id="999999", global_id="123456789",
                    found=False, kungfu=None, kungfu_id=None, lane="unknown",
                    kungfu_freshness="unknown", classification_metadata_version=1,
                    local_win_packet=None, equipment_status="binding_invalid")
            else:
                row = {"rank": rank, "name": "合成%d" % rank, "server": "旧服", "zone": "电信区",
                    "score": 2500, "game_role_id": str(1000+rank), "global_id": str(1000000+rank),
                    "found": True, "kungfu": "灵素", "kungfu_id": 10626, "lane": "healer",
                    "kungfu_freshness": "fresh", "classification_metadata_version": 1,
                    "local_win_packet": None}
            members.append(row)
        view = aggregate_equipment_view(timestamp=ANCHOR, scope=deepcopy(SCOPE), members=members,
            checked_at=NOW-1, completed_at=NOW-1,
            member_revision=ranking_member_revision(SCOPE, members), policy_revision="frozen-policy")
        baseline = {"_id": ObjectId(), "timestamp": ANCHOR, "schema_version": 2,
            "ranking_display_kind": "current", "current_season": SCOPE["season_id"],
            "kungfu_cache_scope": deepcopy(SCOPE), "ranking_cache_time": ANCHOR,
            "generated_at": NOW-1, "default_week": 48, "week_info": "合成原榜",
            "equipment_source": "local_win_v2", "equipment_complete": True,
            "equipment_view": view, "member_revision": view["member_revision"],
            "equipment_view_revision": view["equipment_view_revision"],
            "kungfu_statistics": _summary_statistics(view)}
        def build(replacement):
            return build_repaired_snapshot(baseline, [replacement], expected_unknown_ranks=[989],
                completed_at=NOW, source_rows={989: raw}, source_cache_time=ANCHOR, now=NOW)
        repaired = build(result)
        validate_equipment_view(repaired["equipment_view"])
        selected = repaired["equipment_view"]["members"][988]
        self.assertEqual(selected["binding_revision"], personal_binding_revision(selected, SCOPE))
        self.assertEqual(repaired["kungfu_statistics"]["top_1000"]["total_valid_count"], 1000)
        for old, new in zip(members, repaired["equipment_view"]["members"]):
            if old["rank"] != 989:
                self.assertEqual(BSON.encode(old), BSON.encode(new))
        for public in (public_display_member(selected), public_equipment_view(repaired["equipment_view"])["members"][988]):
            text = json.dumps(public, ensure_ascii=False)
            for private in ("latest_record", "history_sk01", "person_id", "ranking_personal_history_evidence", "SK01-"):
                self.assertNotIn(private, text)
            self.assertEqual(public["kungfu"], "幽罗引")
            self.assertEqual(public["local_win_packet"]["teammates"], [])
            self.assertEqual(public["local_win_packet"]["equipment_state"], "unknown")
            self.assertIsNone(public["local_win_packet"]["weapon_name"])
            self.assertIn(public.get("global_id"), (None, ""))
        changed = deepcopy(result)
        changed["ranking_personal_history_evidence"]["latest_record"]["kungfu_id"] = 10014
        altered = build(changed)
        self.assertNotEqual(personal_binding_revision(result, SCOPE), personal_binding_revision(changed, SCOPE))
        self.assertNotEqual(repaired["member_revision"], altered["member_revision"])
        self.assertNotEqual(repaired["equipment_view_revision"], altered["equipment_view_revision"])
        self.assertEqual(request.await_count, 2)
        repo.read_self_weapon.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
