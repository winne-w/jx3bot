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
