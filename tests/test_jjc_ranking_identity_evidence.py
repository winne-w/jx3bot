import copy
import asyncio
import unittest
from unittest.mock import AsyncMock

from src.services.jx3.jjc_ranking_identity_evidence import RankingIdentityEvidenceService
from tests.test_jjc_ranking_history_repo import document, GID, SCOPE, ANCHOR


MEMBER = {"server": "旧服", "name": "旧名", "zone": "电信区", "game_role_id": "101"}


class Repo:
    def __init__(self, rows):
        self.rows = rows

    async def read_identity_candidates(self, locator, scope, anchor):
        return {"status": "ok", "documents": copy.deepcopy(self.rows),
                "observed_from": ANCHOR, "observed_to": ANCHOR,
                "fingerprint": "fixture-fingerprint"}


def replay_response(ids, *, current=False):
    return {"code": 0, "data": {"pvp_type": 3, "players": [
        {"global_role_id": gid, "role_id": 101 + i if current else 900 + i,
         "role_name": ("旧名·旧服" if i == 0 and current else "曾用{}·旧服".format(i)),
         "zone": "电信区", "team": 1 if i < 3 else 2}
        for i, gid in enumerate(ids)]}}


class IdentityEvidenceTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def historical_zone_row(gid=GID):
        row = document(2, stamp=19500, gid=gid)
        row["data"]["detail"]["team1"]["players_info"][0].update(
            role_id="101", global_id=gid, zone="历史大区")
        row["data"]["replay"]["data"]["players"][0]["zone"] = "历史大区"
        return row

    async def test_same_gid_historical_zone_with_exact_witness_is_classification_only(self):
        rows = [self.historical_zone_row(), document()]
        original = copy.deepcopy(rows)
        identity = dict(MEMBER, _id="fixture-identity", global_id=GID)
        result = await RankingIdentityEvidenceService(Repo(rows)).resolve(MEMBER, identity, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["global_id"], GID)
        self.assertIs(result["classification_only"], True)
        self.assertIs(result["ranking_identity_evidence"]["classification_only"], True)
        self.assertNotIn("canonical_identity_id", result)
        self.assertNotIn("canonical_identity_id", result["ranking_identity_evidence"])
        self.assertEqual(result["ranking_identity_evidence"]["match_ids"], [1])
        self.assertEqual(rows, original)

    async def test_ordinary_exact_zone_proof_keeps_existing_canonical_contract(self):
        identity = dict(MEMBER, _id="fixture-identity", global_id=GID)
        result = await RankingIdentityEvidenceService(Repo([document()])).resolve(
            MEMBER, identity, SCOPE, ANCHOR)
        self.assertEqual(result["canonical_identity_id"], "fixture-identity")
        self.assertNotIn("classification_only", result)
        self.assertNotIn("classification_only", result["ranking_identity_evidence"])

    async def test_historical_zone_alone_or_wrong_current_name_cannot_authorize(self):
        for rows in ([self.historical_zone_row()],
                     [self.historical_zone_row(), document(name="different-name")]):
            with self.subTest(count=len(rows)):
                request = AsyncMock()
                result = await RankingIdentityEvidenceService(Repo(rows), request=request).resolve(
                    MEMBER, None, SCOPE, ANCHOR, allow_remote=True)
                self.assertEqual(result["reason"], "identity_zone_unverified")
                request.assert_not_awaited()

    async def test_historical_zone_different_gid_cannot_hide_behind_current_witness(self):
        row = self.historical_zone_row(gid=str(int(GID) + 1))
        result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "identity_ambiguous")

    async def test_historical_zone_without_any_target_gid_still_fails(self):
        row = self.historical_zone_row()
        row["data"]["detail"]["team1"]["players_info"][0].pop("global_id")
        row["data"]["replay"]["data"]["players"][0].pop("global_role_id")
        result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "identity_zone_unverified")

    async def test_historical_detail_without_gid_can_use_exact_same_match_replay_connection(self):
        row = self.historical_zone_row()
        row["data"]["detail"]["team1"]["players_info"][0].pop("global_id")
        result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "verified")
        self.assertTrue(result["classification_only"])

    async def test_historical_detail_connection_constrains_gid_when_replay_local_id_is_zero(self):
        for same_gid in (True, False):
            with self.subTest(same_gid=same_gid):
                gid = GID if same_gid else str(int(GID) + 20)
                row = self.historical_zone_row(gid=gid)
                detail = row["data"]["detail"]
                replay = row["data"]["replay"]["data"]
                detail["team1"]["players_info"][0].pop("global_id")
                replay["players"][0]["role_id"] = 0
                # This other server's local ID makes the historical document
                # visible to the role-ID query, but cannot identify our target.
                detail["team1"]["players_info"][1].update(
                    role_id="101", server="另服", role_name="旁观1·另服")
                replay["players"][1].update(role_id=101, role_name="旁观1·另服")
                result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
                    MEMBER, None, SCOPE, ANCHOR)
                if same_gid:
                    self.assertEqual(result["status"], "verified")
                    self.assertTrue(result["classification_only"])
                    self.assertEqual(result["ranking_identity_evidence"]["match_ids"], [1])
                else:
                    self.assertEqual(result["reason"], "identity_ambiguous")

    async def test_all_replay_gid_candidates_connected_to_one_historical_target_constrain_identity(self):
        row = self.historical_zone_row()
        detail = row["data"]["detail"]
        replay = row["data"]["replay"]["data"]
        detail["team1"]["players_info"][0].pop("global_id")
        replay["players"][0]["role_id"] = 0
        # Both zero-ID rows can join the same no-G detail row by exact name.
        # Seeing the expected first G must not hide the second, conflicting G.
        replay["players"][1].update(role_id=0, role_name="旧名·旧服", zone="历史大区")
        detail["team1"]["players_info"][2].update(
            role_id="101", server="另服", role_name="旁观2·另服")
        replay["players"][2].update(role_id=101, role_name="旁观2·另服")
        result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "identity_ambiguous")

    async def test_same_match_zone_conflict_remains_hard_failure(self):
        row = self.historical_zone_row()
        row["data"]["replay"]["data"]["players"][0]["zone"] = MEMBER["zone"]
        result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_complete_record_missing_all_zone_evidence_still_fails(self):
        row = self.historical_zone_row()
        row["data"]["detail"]["team1"]["players_info"][0].pop("zone")
        row["data"]["replay"]["data"]["players"][0].pop("zone")
        result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "identity_zone_unverified")

    async def test_original_current_locator_witness_verifies_numeric_gid(self):
        result = await RankingIdentityEvidenceService(Repo([document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["global_id"], GID)
        self.assertEqual(result["ranking_identity_evidence"]["scope"], SCOPE)
        self.assertEqual(result["ranking_identity_evidence"]["anchor"], ANCHOR)

    async def test_identity_document_alone_is_not_verified(self):
        identity = dict(MEMBER, global_id=GID)
        result = await RankingIdentityEvidenceService(Repo([])).resolve(MEMBER, identity, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "unknown")

    async def test_same_role_id_old_name_does_not_prove_current_locator(self):
        member = dict(MEMBER, name="新名")
        result = await RankingIdentityEvidenceService(Repo([document()])).resolve(member, None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "unknown")

    async def test_existing_numeric_gid_contradiction_is_rejected(self):
        member = dict(MEMBER, global_id=str(int(GID) + 1))
        result = await RankingIdentityEvidenceService(Repo([document()])).resolve(member, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "identity_conflict")

    async def test_multiple_numeric_ids_for_same_locator_are_ambiguous(self):
        rows = [document(), document(2, gid=str(int(GID) + 1))]
        result = await RankingIdentityEvidenceService(Repo(rows)).resolve(MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "identity_ambiguous")

    async def test_historical_alias_with_same_gid_does_not_invalidate_current_witness(self):
        rows = [document(), document(2, name="历史名")]
        result = await RankingIdentityEvidenceService(Repo(rows)).resolve(MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "verified")

    async def test_at_suffix_is_preserved(self):
        row = document(name="旧名@来源服")
        result = await RankingIdentityEvidenceService(Repo([row])).resolve(
            dict(MEMBER, name="旧名@来源服"), None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "verified")

    async def test_three_history_rosters_with_unique_intersection_bridge_changed_id(self):
        responses = [{"code": 0, "data": {"role_info": {
            "role_id": "101", "zone": "电信区", "server": "旧服", "name": "旧名",
            "global_role_id": "SK01-FIXTURE-IDENTITY"}}},
            {"code": 0, "data": [{"match_id": i, "start_time": 19000 + i,
                "pvp_type": 3, "global_role_id": "SK01-MATCH-{}".format(i)} for i in (1, 2, 3)]}]
        for base in (200, 300, 400):
            responses.append(replay_response([GID] + [str(base + i) for i in range(1, 6)]))
        request = AsyncMock(side_effect=responses)
        result = await RankingIdentityEvidenceService(Repo([]), request=request).resolve(
            MEMBER, None, SCOPE, ANCHOR, allow_remote=True)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["global_id"], GID)
        self.assertEqual(request.call_count, 5)
        self.assertEqual(request.call_args_list[1].args[1]["global_role_id"], "SK01-FIXTURE-IDENTITY")

    async def test_history_fixed_teammates_remain_ambiguous(self):
        responses = [{"code": 0, "data": {"role_info": {
            "role_id": "101", "zone": "电信区", "server": "旧服", "name": "旧名",
            "global_role_id": "SK01-FIXTURE-IDENTITY"}}},
            {"code": 0, "data": [{"match_id": i, "start_time": 19000 + i, "pvp_type": 3} for i in (1, 2, 3)]}]
        responses += [replay_response([GID, "999"] + [str(base + i) for i in range(4)]) for base in (200, 300, 400)]
        result = await RankingIdentityEvidenceService(Repo([]), request=AsyncMock(side_effect=responses)).resolve(
            MEMBER, None, SCOPE, ANCHOR, allow_remote=True)
        self.assertEqual(result["reason"], "identity_ambiguous")

    async def test_403_stops_without_history_probe(self):
        request = AsyncMock(return_value={"error": "denied", "status_code": 403})
        result = await RankingIdentityEvidenceService(Repo([]), request=request).resolve(
            MEMBER, None, SCOPE, ANCHOR, allow_remote=True)
        self.assertEqual(result["reason"], "upstream_failure")
        self.assertEqual(request.call_count, 1)

    async def test_duplicate_replay_numeric_identity_is_rejected(self):
        row = document()
        row["data"]["replay"]["data"]["players"][1]["global_role_id"] = GID
        result = await RankingIdentityEvidenceService(Repo([row])).resolve(MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_repo_future_document_is_defensively_rejected(self):
        result = await RankingIdentityEvidenceService(Repo([document(stamp=ANCHOR + 1)])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_wrong_zone_cannot_be_verified_by_name(self):
        result = await RankingIdentityEvidenceService(Repo([document()])).resolve(
            dict(MEMBER, zone="双线区"), None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "identity_zone_unverified")

    async def test_malformed_member_strong_id_is_not_ignored(self):
        result = await RankingIdentityEvidenceService(Repo([document()])).resolve(
            dict(MEMBER, global_id="SK01-WRONG-NAMESPACE"), None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "identity_conflict")

    async def test_shared_round_role_budget_prevents_new_probe(self):
        request = AsyncMock()
        result = await RankingIdentityEvidenceService(Repo([]), request=request).resolve(
            MEMBER, None, SCOPE, ANCHOR, allow_remote=True,
            request_context={"identity_bridge_budget": {"roles": 20, "calls": 0}})
        self.assertEqual(result["reason"], "identity_probe_deferred")
        request.assert_not_awaited()

    async def test_request_name_or_server_mismatch_stops_before_history(self):
        request = AsyncMock(return_value={"code": 0, "data": {"role_info": {
            "role_id": "101", "zone": "电信区", "server": "其他服", "name": "旧名",
            "global_role_id": "SK01-FIXTURE-IDENTITY"}}})
        result = await RankingIdentityEvidenceService(Repo([]), request=request).resolve(
            MEMBER, None, SCOPE, ANCHOR, allow_remote=True)
        self.assertEqual(result["reason"], "identity_conflict")
        self.assertEqual(request.call_count, 1)

    async def test_cancelled_caller_does_not_launch_later_history(self):
        entered, finish = asyncio.Event(), asyncio.Event()
        async def request(endpoint, params):
            entered.set()
            await finish.wait()
            return {"code": 0, "data": {"role_info": {
                "role_id": "101", "zone": "电信区", "server": "旧服", "name": "旧名",
                "global_role_id": "SK01-FIXTURE-IDENTITY"}}}
        mocked = AsyncMock(side_effect=request)
        service = RankingIdentityEvidenceService(Repo([]), request=mocked)
        task = asyncio.create_task(service.resolve(MEMBER, None, SCOPE, ANCHOR, allow_remote=True))
        await entered.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        finish.set()
        if service._owners:
            await asyncio.gather(*service._owners)
        self.assertEqual(mocked.call_count, 1)

    async def test_local_identity_rejects_explicit_replay_type_conflict(self):
        for field, value in (("pvp_type", 2), ("match_type", 5), ("pvp_type", True)):
            with self.subTest(field=field, value=value):
                row = document()
                row["data"]["replay"]["data"][field] = value
                result = await RankingIdentityEvidenceService(Repo([row])).resolve(MEMBER, None, SCOPE, ANCHOR)
                self.assertEqual(result["reason"], "evidence_conflict")

    async def test_local_identity_rejects_unrelated_duplicate_numeric_player(self):
        row = document()
        players = row["data"]["replay"]["data"]["players"]
        players[2]["global_role_id"] = players[1]["global_role_id"]
        result = await RankingIdentityEvidenceService(Repo([row])).resolve(MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_local_identity_rejects_team_alias_conflict(self):
        row = document()
        players = row["data"]["replay"]["data"]["players"]
        for index, player in enumerate(players):
            player["team_id"] = "first" if index < 3 else "second"
        players[0]["team"] = "second"
        result = await RankingIdentityEvidenceService(Repo([row])).resolve(MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_local_identity_rejects_valid_size_wrong_team_partition(self):
        row = document()
        for player, label in zip(row["data"]["replay"]["data"]["players"], (0, 0, 1, 0, 1, 1)):
            player["teamId"] = label
        result = await RankingIdentityEvidenceService(Repo([row])).resolve(MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_local_identity_accepts_reversed_explicit_team_labels(self):
        row = document()
        for index, player in enumerate(row["data"]["replay"]["data"]["players"]):
            player["team"] = "second" if index < 3 else "first"
            player["teamId"] = player["team"]
        result = await RankingIdentityEvidenceService(Repo([row])).resolve(MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "verified")

    async def test_local_identity_accepts_missing_optional_replay_structure_fields(self):
        row = document()
        replay = row["data"]["replay"]["data"]
        for key in ("pvp_type", "match_type"):
            replay.pop(key, None)
        for player in replay["players"]:
            for key in ("team", "team_id", "teamId"):
                player.pop(key, None)
        result = await RankingIdentityEvidenceService(Repo([row])).resolve(MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "verified")

    async def test_incomplete_detail_and_complete_witness_can_verify_identity(self):
        partial = document(2, stamp=19500)
        partial["data"]["detail"]["team2"]["players_info"].pop()
        result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["global_id"], GID)
        self.assertEqual(result["ranking_identity_evidence"]["match_ids"], [1])

    async def test_missing_target_detail_still_participates_in_global_uniqueness(self):
        partial = document(2, stamp=19500, gid=str(int(GID) + 20))
        partial["data"]["detail"]["team1"]["players_info"].pop(0)
        result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["reason"], "identity_ambiguous")

    async def test_incomplete_detail_explicit_global_contradiction_still_rejects(self):
        partial = document(2, stamp=19500)
        detail = partial["data"]["detail"]
        detail["team2"]["players_info"].pop()
        detail["team1"]["players_info"][0]["global_id"] = str(int(GID) + 20)
        result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_incomplete_detail_other_row_with_target_role_id_is_conflict(self):
        partial = document(2, stamp=19500)
        detail = partial["data"]["detail"]
        detail["team2"]["players_info"].pop()
        detail["team1"]["players_info"][1]["role_id"] = "101"
        result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_only_incomplete_detail_never_authorizes_identity(self):
        partial = document()
        partial["data"]["detail"]["team2"]["players_info"].pop()
        result = await RankingIdentityEvidenceService(Repo([partial])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["reason"], "evidence_incomplete")

    async def test_incomplete_detail_target_missing_can_use_other_complete_witness(self):
        partial = document(2, stamp=19500)
        partial["data"]["detail"]["team1"]["players_info"].pop(0)
        result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["ranking_identity_evidence"]["match_ids"], [1])

    async def test_incomplete_detail_type_contradiction_still_rejects(self):
        partial = document(2, stamp=19500)
        partial["data"]["detail"]["team2"]["players_info"].pop()
        partial["data"]["detail"]["basic_info"]["type"] = 5
        result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_incomplete_detail_visible_team_partition_contradiction_rejects(self):
        partial = document(2, stamp=19500)
        partial["data"]["detail"]["team2"]["players_info"].pop()
        for player, label in zip(partial["data"]["replay"]["data"]["players"], (0, 0, 1, 0, 1, 1)):
            player["team_id"] = label
        result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_five_player_detail_and_replay_use_only_other_complete_witness(self):
        partial = document(2, stamp=19500)
        partial["data"]["detail"]["team2"]["players_info"].pop()
        partial["data"]["replay"]["data"]["players"].pop()
        for player in partial["data"]["replay"]["data"]["players"]:
            player["team"] = "回放阵容队"
        result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["ranking_identity_evidence"]["match_ids"], [1])

    async def test_partial_replay_still_contributes_different_gid_without_detail_target(self):
        partial = document(2, stamp=19500, gid=str(int(GID) + 20))
        partial["data"]["detail"]["team1"]["players_info"].pop(0)
        partial["data"]["replay"]["data"]["players"].pop()
        result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "identity_ambiguous")

    async def test_missing_replay_gid_keeps_unique_same_match_detail_gid_constraint(self):
        for same_gid in (False, True):
            for missing_gid in (None, "", "absent"):
                for partial_rosters in (False, True):
                    with self.subTest(same_gid=same_gid, missing_gid=missing_gid, partial=partial_rosters):
                        row = document(2, stamp=19500)
                        detail = row["data"]["detail"]
                        replay = row["data"]["replay"]["data"]
                        detail["team1"]["players_info"][0]["global_id"] = GID if same_gid else str(int(GID) + 20)
                        self.assertEqual(detail["team1"]["players_info"][0]["role_id"], "")
                        if missing_gid == "absent":
                            replay["players"][0].pop("global_role_id")
                        else:
                            replay["players"][0]["global_role_id"] = missing_gid
                        if partial_rosters:
                            detail["team2"]["players_info"].pop()
                            replay["players"].pop()
                        result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
                            MEMBER, None, SCOPE, ANCHOR)
                        if same_gid:
                            self.assertEqual(result["status"], "verified")
                            self.assertEqual(result["ranking_identity_evidence"]["match_ids"], [1])
                        else:
                            self.assertEqual(result["reason"], "identity_ambiguous")

    async def test_historical_detail_zone_with_known_gid_can_only_classify_from_another_witness(self):
        row = document(2, stamp=19500)
        row["data"]["replay"]["data"]["players"][0].pop("global_role_id")
        detail_player = row["data"]["detail"]["team1"]["players_info"][0]
        detail_player.update(global_id=GID, zone="双线区")
        result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "verified")
        self.assertTrue(result["classification_only"])
        self.assertEqual(result["ranking_identity_evidence"]["match_ids"], [1])

    async def test_missing_replay_gid_with_detail_gid_alone_never_authorizes(self):
        row = document(2, stamp=19500)
        row["data"]["replay"]["data"]["players"][0].pop("global_role_id")
        row["data"]["detail"]["team1"]["players_info"][0]["global_id"] = GID
        request = AsyncMock()
        result = await RankingIdentityEvidenceService(Repo([row]), request=request).resolve(
            MEMBER, None, SCOPE, ANCHOR, allow_remote=True)
        self.assertEqual(result["reason"], "evidence_incomplete")
        request.assert_not_awaited()

    async def test_missing_replay_gid_does_not_relax_explicit_same_match_locator_conflict(self):
        row = document(2, stamp=19500)
        row["data"]["replay"]["data"]["players"][0].pop("global_role_id")
        row["data"]["detail"]["team1"]["players_info"][0].update(
            global_id=GID, role_id="999")
        result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_partial_detail_numeric_locator_remains_constraint_when_replay_target_missing(self):
        for same_gid in (False, True):
            with self.subTest(same_gid=same_gid):
                partial = document(2, stamp=19500)
                detail = partial["data"]["detail"]
                detail["team2"]["players_info"].pop()
                detail["team1"]["players_info"][0].update(
                    role_id="101", global_id=GID if same_gid else str(int(GID) + 20))
                partial["data"]["replay"]["data"]["players"].pop(0)
                result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
                    MEMBER, None, SCOPE, ANCHOR)
                if same_gid:
                    self.assertEqual(result["status"], "verified")
                    self.assertEqual(result["ranking_identity_evidence"]["match_ids"], [1])
                else:
                    self.assertEqual(result["reason"], "identity_ambiguous")

    async def test_partial_replay_missing_target_does_not_invent_identity_or_authorize(self):
        partial = document(2, stamp=19500)
        partial["data"]["replay"]["data"]["players"].pop(0)
        service = RankingIdentityEvidenceService(Repo([partial]))
        result = await service.resolve(MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_incomplete")
        result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["ranking_identity_evidence"]["match_ids"], [1])

    async def test_only_five_player_detail_and_replay_never_authorize(self):
        partial = document()
        partial["data"]["detail"]["team2"]["players_info"].pop()
        partial["data"]["replay"]["data"]["players"].pop()
        result = await RankingIdentityEvidenceService(Repo([partial])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_incomplete")

    async def test_partial_replay_visible_contradictions_block_complete_witness(self):
        def wrong_gid(detail, replay):
            detail["team1"]["players_info"][0]["global_id"] = str(int(GID) + 20)
        def duplicate_gid(detail, replay):
            replay["players"][2]["global_role_id"] = replay["players"][1]["global_role_id"]
        def duplicate_local_id(detail, replay):
            replay["players"][2]["role_id"] = replay["players"][1]["role_id"]
        def wrong_type(detail, replay):
            replay["pvp_type"] = 2
        def wrong_partition(detail, replay):
            for player, label in zip(replay["players"], (0, 0, 1, 0, 1)):
                player["teamId"] = label
        def alias_conflict(detail, replay):
            replay["players"][1].update(team=1, team_id=2)
        def wrong_zone(detail, replay):
            replay["players"][1]["zone"] = "双线区"
        def wrong_locator(detail, replay):
            replay["players"][1]["role_name"] = "他人·旧服"
            detail["team1"]["players_info"][1]["role_id"] = "102"
        for mutate in (wrong_gid, duplicate_gid, duplicate_local_id, wrong_type,
                       wrong_partition, alias_conflict, wrong_zone, wrong_locator):
            with self.subTest(mutate=mutate.__name__):
                partial = document(2, stamp=19500)
                detail, replay = partial["data"]["detail"], partial["data"]["replay"]["data"]
                detail["team2"]["players_info"].pop()
                replay["players"].pop()
                mutate(detail, replay)
                result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
                    MEMBER, None, SCOPE, ANCHOR)
                self.assertEqual(result["reason"], "evidence_conflict")

    async def test_partial_replay_valid_explicit_partition_can_coexist_with_witness(self):
        partial = document(2, stamp=19500)
        partial["data"]["detail"]["team2"]["players_info"].pop()
        players = partial["data"]["replay"]["data"]["players"]
        players.pop()
        for index, player in enumerate(players):
            player["teamId"] = "left" if index < 3 else "right"
        result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "verified")

    async def test_absent_first_detail_team_does_not_hide_visible_second_team_conflict(self):
        partial = document(2, stamp=19500)
        detail = partial["data"]["detail"]
        detail.pop("team1")
        replay_players = partial["data"]["replay"]["data"]["players"]
        for index, player in enumerate(replay_players):
            player["team_id"] = "left" if index < 3 else "right"
        result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["status"], "verified")
        replay_players[4]["team_id"] = "left"
        replay_players[0]["team_id"] = "right"
        result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "evidence_conflict")

    async def test_local_role_ids_may_repeat_across_explicit_servers(self):
        for partial in (False, True):
            with self.subTest(partial=partial):
                row = document(2, stamp=19500)
                detail = row["data"]["detail"]
                replay = row["data"]["replay"]["data"]
                detail["team1"]["players_info"][0]["role_id"] = "101"
                detail["team1"]["players_info"][1].update(
                    role_id="101", server="新服", role_name="旁观1·新服")
                replay["players"][1].update(role_id="101", role_name="旁观1·新服")
                if partial:
                    detail["team2"]["players_info"].pop()
                    replay["players"].pop()
                result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
                    MEMBER, None, SCOPE, ANCHOR)
                self.assertEqual(result["status"], "verified")

    async def test_unrelated_zero_local_role_id_is_missing_but_global_identity_remains_usable(self):
        for sentinel in (0, "0"):
            for partial in (False, True):
                with self.subTest(sentinel=sentinel, partial=partial):
                    row = document(2, stamp=19500)
                    row["data"]["replay"]["data"]["players"][1]["role_id"] = sentinel
                    if partial:
                        row["data"]["detail"]["team2"]["players_info"].pop()
                        row["data"]["replay"]["data"]["players"].pop()
                    result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
                        MEMBER, None, SCOPE, ANCHOR)
                    self.assertEqual(result["status"], "verified")

    async def test_only_exact_zero_sentinel_is_accepted_for_unrelated_role_id(self):
        for invalid in (False, True, -1, "-1", 0.0, "00", "SK01-WRONG-NAMESPACE"):
            with self.subTest(invalid=invalid):
                row = document(2, stamp=19500)
                row["data"]["replay"]["data"]["players"][1]["role_id"] = invalid
                result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
                    MEMBER, None, SCOPE, ANCHOR)
                self.assertEqual(result["reason"], "evidence_conflict")

    async def test_zero_local_match_metadata_requires_another_complete_witness(self):
        for container in ("detail", "replay"):
            for sentinel in (0, "0"):
                for partial in (False, True):
                    with self.subTest(container=container, sentinel=sentinel, partial=partial):
                        row = document(2, stamp=19500)
                        metadata = row["data"]["detail"] if container == "detail" else row["data"]["replay"]["data"]
                        metadata["match_id"] = sentinel
                        if partial:
                            row["data"]["detail"]["team2"]["players_info"].pop()
                            row["data"]["replay"]["data"]["players"].pop()
                        request = AsyncMock()
                        result = await RankingIdentityEvidenceService(Repo([row]), request=request).resolve(
                            MEMBER, None, SCOPE, ANCHOR, allow_remote=True)
                        self.assertEqual(result["reason"], "evidence_incomplete")
                        request.assert_not_awaited()
                        result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
                            MEMBER, None, SCOPE, ANCHOR)
                        self.assertEqual(result["status"], "verified")
                        self.assertEqual(result["ranking_identity_evidence"]["match_ids"], [1])

    async def test_zero_local_match_metadata_does_not_hide_other_global_identity(self):
        row = document(2, stamp=19500, gid=str(int(GID) + 20))
        row["data"]["replay"]["data"]["match_id"] = 0
        result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
            MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "identity_ambiguous")

    async def test_nonzero_or_malformed_local_match_metadata_still_conflicts(self):
        for container in ("detail", "replay"):
            for invalid in (1, -1, "-1", False, True, 0.0, 2.0, "00", "not-a-match"):
                with self.subTest(container=container, invalid=invalid):
                    row = document(2, stamp=19500)
                    metadata = row["data"]["detail"] if container == "detail" else row["data"]["replay"]["data"]
                    metadata["match_id"] = invalid
                    result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
                        MEMBER, None, SCOPE, ANCHOR)
                    self.assertEqual(result["reason"], "evidence_conflict")

    async def test_outer_match_id_cannot_use_zero_sentinel(self):
        for invalid in (0, "0", False, 0.0):
            with self.subTest(invalid=invalid):
                row = document(2, stamp=19500)
                row["match_id"] = invalid
                result = await RankingIdentityEvidenceService(Repo([row, document()])).resolve(
                    MEMBER, None, SCOPE, ANCHOR)
                self.assertEqual(result["reason"], "evidence_conflict")

    async def test_remote_replay_match_id_zero_remains_conflict(self):
        replay = replay_response([GID] + [str(200 + i) for i in range(1, 6)], current=True)
        replay["data"]["match_id"] = 0
        request = AsyncMock(side_effect=[
            {"code": 0, "data": {"role_info": {
                "role_id": "101", "zone": "电信区", "server": "旧服", "name": "旧名",
                "global_role_id": "SK01-FIXTURE-IDENTITY"}}},
            {"code": 0, "data": [{"match_id": 1, "start_time": 19001, "pvp_type": 3}]}, replay])
        result = await RankingIdentityEvidenceService(Repo([]), request=request).resolve(
            MEMBER, None, SCOPE, ANCHOR, allow_remote=True)
        self.assertEqual(result["reason"], "evidence_conflict")
        self.assertEqual(request.await_count, 3)

    async def test_missing_rosters_are_incomplete_and_malformed_rosters_conflict(self):
        for missing in (None, []):
            with self.subTest(missing=missing):
                partial = document(2, stamp=19500)
                partial["data"]["detail"].pop("team2")
                partial["data"]["replay"]["data"]["players"] = missing
                result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
                    MEMBER, None, SCOPE, ANCHOR)
                self.assertEqual(result["status"], "verified")
        for malformed in ("not a roster", [None], document()["data"]["replay"]["data"]["players"] * 2):
            partial = document(2, stamp=19500)
            partial["data"]["replay"]["data"]["players"] = malformed
            result = await RankingIdentityEvidenceService(Repo([partial, document()])).resolve(
                MEMBER, None, SCOPE, ANCHOR)
            self.assertEqual(result["reason"], "evidence_conflict")

    async def test_local_identity_accepts_shared_descriptive_team_name(self):
        row = document()
        for player in row["data"]["replay"]["data"]["players"]:
            player["team"] = "回放阵容队"
        result = await RankingIdentityEvidenceService(Repo([row])).resolve(MEMBER, None, SCOPE, ANCHOR)
        self.assertEqual("verified", result["status"])

    async def test_remote_current_witness_accepts_shared_descriptive_team_name(self):
        replay = replay_response([GID] + [str(200 + i) for i in range(5)], current=True)
        for player in replay["data"]["players"]:
            player["team"] = "回放阵容队"
        request = AsyncMock(side_effect=[{"code": 0, "data": {"role_info": {
            "role_id": "101", "zone": "电信区", "server": "旧服", "name": "旧名",
            "global_role_id": "SK01-FIXTURE-IDENTITY"}}},
            {"code": 0, "data": [{"match_id": 1, "start_time": 19001, "pvp_type": 3}]}, replay])
        result = await RankingIdentityEvidenceService(Repo([]), request=request).resolve(
            MEMBER, None, SCOPE, ANCHOR, allow_remote=True)
        self.assertEqual("verified", result["status"])
        self.assertEqual(3, request.await_count)

    async def test_remote_bridge_rejects_team_alias_conflict_before_more_replays(self):
        first = replay_response([GID] + [str(200 + i) for i in range(1, 6)])
        first["data"]["players"][0]["team_id"] = 2
        request = AsyncMock(side_effect=[
            {"code": 0, "data": {"role_info": {
                "role_id": "101", "zone": "电信区", "server": "旧服", "name": "旧名",
                "global_role_id": "SK01-FIXTURE-IDENTITY"}}},
            {"code": 0, "data": [{"match_id": i, "start_time": 19000 + i,
                                   "pvp_type": 3} for i in (1, 2, 3)]},
            first,
        ])
        result = await RankingIdentityEvidenceService(Repo([]), request=request).resolve(
            MEMBER, None, SCOPE, ANCHOR, allow_remote=True)
        self.assertEqual(result["reason"], "evidence_conflict")
        self.assertEqual(request.call_count, 3)


if __name__ == "__main__":
    unittest.main()
