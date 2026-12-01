"""Account-less self history cannot grant equipment or numeric identity rights."""
import copy
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from src.domain.jjc_personal_history import (
    digest, personal_binding_revision, ranking_personal_provenance,
    validate_personal_member, validate_provenance,
)
from src.services.jx3.jjc_ranking_personal_history import RankingPersonalHistoryService
from src.storage.mongo_repos.jjc_ranking_personal_history_repo import JjcRankingPersonalHistoryRepo
from tests.test_jjc_ranking_personal_history import (
    ANCHOR, NOW, SCOPE, history_rows, make_personal_member, member, raw_row,
)


def accountless_row():
    row = raw_row()
    row["personId"] = ""
    row["personInfo"]["person"]["id"] = ""
    return row


def accountless_member():
    row = make_personal_member()
    row["ranking_personal_history_evidence"]["provenance"] = ranking_personal_provenance(accountless_row(), 48)
    row["local_win_packet"]["missing_reasons"]["weapon"] = "personal_weapon_account_missing"
    row["ranking_personal_history_evidence"]["packet_digest"] = digest(row["local_win_packet"])
    return row


class AccountlessDomainTests(unittest.TestCase):
    def test_empty_account_sources_become_none_only_with_two_agreeing_sk01s(self):
        for values in ((None, ""), ("", None), (None, None)):
            row = accountless_row()
            row["personId"], row["personInfo"]["person"]["id"] = values
            source = ranking_personal_provenance(row, 48)
            self.assertIsNone(source["person_id"])
            validate_provenance(source)
        for missing in ("globalId", "gameGlobalRoleId"):
            row = accountless_row()
            (row if missing == "globalId" else row["personInfo"]).pop(missing)
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                ranking_personal_provenance(row, 48)
        row = accountless_row()
        row["globalId"] = "SK01-different"
        with self.assertRaises(ValueError):
            ranking_personal_provenance(row, 48)

    def test_illegal_nonempty_or_conflicting_accounts_never_become_missing(self):
        for value in (False, 0, 42, [], {}, " ", " padded "):
            row = accountless_row()
            row["personId"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                ranking_personal_provenance(row, 48)
        row = raw_row()
        row["personId"] = "different-account"
        with self.assertRaises(ValueError):
            ranking_personal_provenance(row, 48)

    def test_legacy_account_sources_keep_single_sk01_and_exact_proof_shape(self):
        for missing in ("globalId", "gameGlobalRoleId"):
            row = raw_row()
            (row if missing == "globalId" else row["personInfo"]).pop(missing)
            source = ranking_personal_provenance(row, 48)
            self.assertEqual(source["history_sk01"], "SK01-FIXTURE-ORIGINAL")
            self.assertEqual(source["person_id"], "fixture-account")
            self.assertEqual(source["raw_row_fingerprint"], digest(row))
            self.assertEqual(set(source), {"source", "tag", "rank", "score", "locator",
                "history_sk01", "person_id", "raw_row_fingerprint"})
        row = make_personal_member()
        before, revision = copy.deepcopy(row), personal_binding_revision(row, SCOPE)
        validate_personal_member(row, SCOPE, NOW)
        self.assertEqual(row, before)
        self.assertEqual(personal_binding_revision(row, SCOPE), revision)

    def test_reader_accepts_frozen_accountless_classification_and_rejects_borrowed_weapon(self):
        row = accountless_member()
        validate_personal_member(row, SCOPE, NOW)
        for state in ("purple", "legendary"):
            changed = copy.deepcopy(row)
            changed["local_win_packet"].update(equipment_state=state, weapon_name="wrong-role",
                weapon_quality=4, weapon_icon=None)
            changed["ranking_personal_history_evidence"]["packet_digest"] = digest(changed["local_win_packet"])
            with self.subTest(state=state), self.assertRaises(ValueError):
                validate_personal_member(changed, SCOPE, NOW)
        for field, value in (("server", "other-server"), ("zone", "other-zone"), ("total_mmr", 2501)):
            changed = copy.deepcopy(row)
            changed["ranking_personal_history_evidence"]["latest_win"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_personal_member(changed, SCOPE, NOW)


class AccountlessServiceTests(unittest.IsolatedAsyncioTestCase):
    def service(self, rows=None, repo=None):
        request = AsyncMock(return_value={"code": 0, "data": rows or history_rows()})
        repo = repo or SimpleNamespace(read_self_weapon=AsyncMock(side_effect=AssertionError("no weapon read")))
        return RankingPersonalHistoryService(repo, request, clock=lambda: NOW), request, repo

    async def test_two_observations_classify_with_zero_weapon_io(self):
        service, request, repo = self.service()
        result = await service.resolve(member(), ranking_personal_provenance(accountless_row(), 48), SCOPE, ANCHOR)
        self.assertTrue(result["found"])
        self.assertEqual(result["kungfu"], "灵素")
        self.assertEqual(result["kungfu_history_evidence"]["sample_count"], 10)
        self.assertEqual(request.await_count, 2)
        repo.read_self_weapon.assert_not_awaited()
        self.assertEqual(result["local_win_packet"]["missing_reasons"]["weapon"], "personal_weapon_account_missing")
        self.assertEqual(result["local_win_packet"]["equipment_state"], "unknown")
        self.assertFalse(result["weapon_checked"])
        self.assertEqual(result["local_win_packet"]["teammates"], [])
        self.assertNotIn("global_id", result)
        self.assertNotIn("display_identity_id", result)
        validate_personal_member(result, SCOPE, NOW)

    async def test_head_loss_or_wrong_server_zone_score_does_not_find_an_older_matching_win(self):
        for field, value in (("won", False), ("server", "other-server"),
                             ("zone", "other-zone"), ("total_mmr", 2501)):
            rows = history_rows()
            rows.insert(0, dict(rows[0], match_id=100, start_time=19001))
            rows[0][field] = value
            service, request, repo = self.service(rows)
            result = await service.resolve(member(), ranking_personal_provenance(accountless_row(), 48), SCOPE, ANCHOR)
            with self.subTest(field=field):
                self.assertFalse(result["found"])
                self.assertEqual(result["reason"], "personal_historical_server_unverified")
                self.assertEqual(request.await_count, 1)
                repo.read_self_weapon.assert_not_awaited()

    async def test_anchor_and_double_observation_guards_still_apply_without_account(self):
        future = dict(history_rows()[0], match_id=100, start_time=ANCHOR+1, server="future-server")
        service, request, _ = self.service([future]+history_rows())
        source = ranking_personal_provenance(accountless_row(), 48)
        result = await service.resolve(member(), source, SCOPE, ANCHOR)
        self.assertTrue(result["found"])
        first, second = history_rows(), history_rows()
        second[1]["kungfu"] = "butian"
        request.side_effect = [{"code": 0, "data": first}, {"code": 0, "data": second}]
        result = await service.resolve(member(), source, SCOPE, ANCHOR)
        self.assertFalse(result["found"])
        self.assertEqual(result["reason"], "personal_history_changed")

    async def test_direct_repo_entry_rejects_missing_account_before_any_database_access(self):
        class NoDatabase:
            def __getattr__(self, key):
                raise AssertionError("database accessed: " + key)
        source = ranking_personal_provenance(accountless_row(), 48)
        latest = make_personal_member()["ranking_personal_history_evidence"]["latest_win"]
        result = await JjcRankingPersonalHistoryRepo(db=NoDatabase()).read_self_weapon(source, latest, SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "personal_weapon_account_missing")
        self.assertEqual(result["packet"]["equipment_state"], "unknown")
        self.assertIsNone(result["packet"]["weapon_name"])

    async def test_nullable_account_passes_real_frozen_view_and_stays_private(self):
        from src.services.jx3.jjc_ranking_equipment_view import JjcRankingEquipmentViewService
        from src.services.jx3.jjc_ranking_equipment import public_equipment_view
        from src.utils.jjc_equipment_schema import validate_equipment_view
        from tests.test_jjc_ranking_equipment_view import FakeIdentities, FakeInspect, FakeSnapshots, FakeStats
        identities, inspect, snapshots = FakeIdentities([]), FakeInspect(), FakeSnapshots()
        service = JjcRankingEquipmentViewService(stats_repo=FakeStats(), identity_repo=identities,
            inspect_repo=inspect, snapshot_repo=snapshots, scope=SCOPE, clock=lambda: NOW)
        self.addAsyncCleanup(service.close)
        row = accountless_member()
        frozen = await service.build_frozen_view(timestamp=ANCHOR, members=[row])
        validate_equipment_view(frozen)
        public = public_equipment_view(frozen)["members"][0]
        self.assertEqual(public["kungfu"], "灵素")
        self.assertEqual(public["local_win_packet"]["equipment_state"], "unknown")
        self.assertEqual(public["local_win_packet"]["teammates"], [])
        self.assertNotIn("ranking_personal_history_evidence", public)
        self.assertNotIn("history_sk01", str(public))
        self.assertNotIn("person_id", str(public))
        self.assertEqual(identities.calls, [])
        self.assertEqual(inspect.calls, [])
        self.assertEqual(snapshots.calls, [])


if __name__ == "__main__":
    unittest.main()
