"""Personal-only evidence remains private and distinct in mixed ranking views."""
from copy import deepcopy
import json
import importlib
from pathlib import Path
import shutil
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from src.services.jx3.jjc_ranking_display import public_display_member
from src.services.jx3.jjc_ranking_equipment import (
    aggregate_equipment_view, apply_revocations, equipment_view_statistics, public_equipment_view,
)
from src.utils.jjc_equipment_schema import ranking_member_revision, validate_equipment_view
from tests.jjc_equipment_fixtures import CHECKED_AT, SCOPE, TIMESTAMP, equipped_member, revoked


def personal_public_input(rank=1, state="purple"):
    """Projection input; full private proof validity is tested with core fixtures."""
    row = equipped_member(rank, state)
    for key in ("global_id", "identity_id", "display_identity_id", "display_locator"):
        row.pop(key, None)
    row.update(classification_metadata_version=1, kungfu_freshness="personal_history",
        kungfu_source="ranking_personal_history", kungfu_acquisition="history",
        global_role_id="SK01-private-history-id", person_id="private-account",
        ranking_personal_history_evidence={"private": "ranking-source-proof"},
        kungfu_history_evidence={"algorithm": "personal_recent_wins_v1", "algorithm_version": 1,
            "window_start": SCOPE["season_start"], "window_end": CHECKED_AT,
            "observed_at": CHECKED_AT-100, "sample_count": 3, "winning_count": 3,
            "match_ids": [101, 102, 103], "person_id": "private-account",
            "global_role_id": "SK01-private-history-id", "raw": {"private": "response"}})
    row["local_win_packet"].update(source="personal_history_v1", team_ready=False, teammates=[])
    return row


def frozen_view(rows):
    return aggregate_equipment_view(timestamp=TIMESTAMP, scope=SCOPE, members=rows,
        checked_at=CHECKED_AT, completed_at=CHECKED_AT+.1,
        member_revision=ranking_member_revision(SCOPE, rows))


def complete_personal_fixture():
    from src.domain.jjc_personal_history import digest, personal_binding_revision
    from tests.test_jjc_ranking_personal_history import make_personal_member, SCOPE, NOW, ANCHOR
    row = make_personal_member()
    row["local_win_packet"].update(equipment_state="purple", weapon_name="本人合成紫武",
        weapon_quality=4, weapon_icon="https://example.invalid/self.png", missing_reasons={})
    row["ranking_personal_history_evidence"]["packet_digest"] = digest(row["local_win_packet"])
    row["binding_revision"] = personal_binding_revision(row, SCOPE)
    return row, deepcopy(SCOPE), NOW, ANCHOR


class PersonalProjectionTests(unittest.TestCase):
    def test_v1_v2_share_personal_packet_whitelist_and_hide_all_private_provenance(self):
        member = personal_public_input()
        member["raw"] = {"history_sk01": "private-history", "person_id": "private-account"}
        member["unrecognized_private_payload"] = {"secret": "private-input"}
        member["local_win_packet"].update(person_id="private-account",
            equipment_snapshot_hash="private-snapshot", proof={"private": "nested"},
            teammates=[{"role_name": "private-team", "global_id": "123", "weapon_name": "private"}])
        before = deepcopy(member)
        rows = [public_display_member(member), public_equipment_view(frozen_view([member]))["members"][0]]
        for row in rows:
            with self.subTest(row=row):
                self.assertNotIn("ranking_personal_history_evidence", row)
                self.assertNotIn("global_role_id", row)
                self.assertNotIn("person_id", row)
                self.assertNotIn("raw", row)
                self.assertNotIn("unrecognized_private_payload", row)
                packet = row["local_win_packet"]
                self.assertEqual("personal_history_v1", packet["source"])
                self.assertEqual([], packet["teammates"])
                self.assertIs(packet["team_ready"], False)
                self.assertNotIn("equipment_snapshot_hash", packet)
                self.assertNotIn("person_id", packet)
                self.assertNotIn("proof", packet)
                evidence = row["kungfu_history_evidence"]
                self.assertEqual("personal_recent_wins_v1", evidence["algorithm"])
                self.assertEqual(["101", "102", "103"], evidence["match_ids"])
                self.assertNotIn("global_role_id", evidence)
                self.assertNotIn("person_id", evidence)
                self.assertNotIn("raw", evidence)
        self.assertEqual(before, member)

    def test_personal_source_and_proof_participate_in_member_revision(self):
        first = personal_public_input()
        revision = ranking_member_revision(SCOPE, [first])
        changed = deepcopy(first)
        changed["ranking_personal_history_evidence"]["private"] = "changed"
        self.assertNotEqual(revision, ranking_member_revision(SCOPE, [changed]))

    def test_five_states_and_weapon_counts_in_one_mixed_view(self):
        rows = [personal_public_input(1, "legendary")]
        for rank, freshness in enumerate(("fresh", "stale", "local_history", "unknown"), 2):
            row = equipped_member(rank)
            row["kungfu_freshness"] = freshness
            if freshness == "unknown":
                row.update(found=False, kungfu=None, kungfu_id=None, lane="unknown")
            rows.append(row)
        stats = equipment_view_statistics(public_equipment_view(frozen_view(rows)))["top_50"]
        cache = stats["kungfu_cache"]
        self.assertEqual([1]*5, [cache[key] for key in ("fresh", "stale", "local_history", "personal_history", "unknown")])
        self.assertEqual(.4, cache["coverage"])
        self.assertEqual(.8, stats["classification_coverage"])
        self.assertEqual([5, 1, 4, 0], [stats["equipment_metrics"][key] for key in ("N", "L", "P", "U")])
        self.assertFalse(stats["dps"]["equipment_incomplete"])

    def test_current_binding_revocation_cannot_remove_independent_personal_weapon(self):
        member = personal_public_input()
        original = frozen_view([member])
        result = apply_revocations(original, [revoked(original, member)])
        self.assertEqual(member["local_win_packet"], result["members"][0]["local_win_packet"])

    def test_personal_weapon_revocation_keeps_source_classification_and_never_uses_old_weapon(self):
        member = personal_public_input()
        original = frozen_view([member])
        result = apply_revocations(original, [revoked(original, member, reason="data_inconsistent")])
        row = result["members"][0]
        self.assertEqual("personal_history_v1", row["local_win_packet"]["source"])
        self.assertEqual("unknown", row["local_win_packet"]["equipment_state"])
        self.assertIsNone(row["local_win_packet"]["weapon_name"])
        self.assertEqual("personal_history", row["kungfu_freshness"])
        self.assertEqual("山居剑意", row["kungfu"])

    def test_qq_counts_independent_personal_history_without_marking_it_as_cache(self):
        from src.renderers.jx3.jjc_ranking import _coverage_label
        stats = equipment_view_statistics(public_equipment_view(frozen_view([personal_public_input()])))["top_50"]
        label = _coverage_label(stats)
        self.assertIn("个人战绩推断 1", label)
        self.assertIn("缓存覆盖 0.0%", label)
        self.assertIn("最近样本", label)


class PersonalFrontendTests(unittest.TestCase):
    def node(self, script, value):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node required for personal source browser contracts")
        result = subprocess.run([node, "-e", script], input=json.dumps(value), text=True,
            capture_output=True, check=True)
        return json.loads(result.stdout)

    def test_real_shared_js_preserves_personal_weapon_and_scoped_revocation(self):
        module = str(Path("public/jjc-equipment-view.js").resolve())
        original = public_equipment_view(frozen_view([personal_public_input()]))
        instructions = [revoked(original, original["members"][0]),
                        revoked(original, original["members"][0], reason="data_inconsistent")]
        script = "const api=require(" + json.dumps(module) + ");const fs=require('fs');const f=JSON.parse(fs.readFileSync(0,'utf8'));"
        script += "const state={current:f.view,frozen:f.view,manifest:{member_revision:f.view.member_revision,frozen_source:'local_win_v2'},revocations:[]};"
        script += "console.log(JSON.stringify([api.equipmentStatistics(f.view).top_50,api.applyResponse(state,{overlay_enabled:false,revocations:[f.instructions[0]]}).current,api.applyResponse(state,{overlay_enabled:false,revocations:[f.instructions[1]]}).current]));"
        stats, ignored, masked = self.node(script, {"view": original, "instructions": instructions})
        self.assertEqual(1, stats["kungfu_cache"]["personal_history"])
        self.assertEqual(1, stats["classification_coverage"])
        self.assertEqual("purple", ignored["members"][0]["local_win_packet"]["equipment_state"])
        self.assertEqual("personal_history_v1", masked["members"][0]["local_win_packet"]["source"])
        self.assertEqual("unknown", masked["members"][0]["local_win_packet"]["equipment_state"])

    def test_both_html_sources_label_personal_match_and_intentionally_hidden_team(self):
        content = Path("public/index.html").read_text(encoding="utf-8")
        self.assertEqual(content, Path("public/jjc-ranking-stats.html").read_text(encoding="utf-8"))
        display = "function renderLocalEquipmentDisplay(" + content.split("function renderLocalEquipmentDisplay(", 1)[1].split("const PEAK_SCOPE_CACHE_KEY", 1)[0]
        history = "function renderKungfuHistoryLabel(" + content.split("function renderKungfuHistoryLabel(", 1)[1].split("function resolveRankingKungfuIconId(", 1)[0]
        script = "const fs=require('fs');function escapeHtml(x){return String(x)};function formatTime(x){return 'at:'+x};function resolveKungfuIconId(){return 10145};const kungfuIconIdByName={};\n" + display + history
        script += "const row=JSON.parse(fs.readFileSync(0,'utf8'));console.log(JSON.stringify([renderLocalEquipmentDisplay(row),renderKungfuHistoryLabel(row)]));"
        row = public_equipment_view(frozen_view([personal_public_input()]))["members"][0]
        label, note = self.node(script, row)
        self.assertIn("个人战绩", label)
        self.assertIn("队友未展示", label)
        self.assertNotIn("本地已同步", label)
        self.assertIn("个人战绩推断", note)
        self.assertIn("3场胜局", note)

    def test_legacy_display_overlay_and_export_cannot_replace_personal_frozen_weapon(self):
        content = Path("public/index.html").read_text(encoding="utf-8")
        apply = "function applyRankingDisplay(" + content.split("function applyRankingDisplay(", 1)[1].split("function mergeRankingDisplay(", 1)[0]
        script = "const fs=require('fs');\n" + apply
        script += "const row=JSON.parse(fs.readFileSync(0,'utf8'));console.log(JSON.stringify([applyRankingDisplay(row,{state:'expired'}),applyRankingDisplay(row,{state:'available',packet:{weapon_ready:true,weapon_name:'wrong-player',weapon_quality:5,team_ready:true,teammates:[{role_name:'wrong-team'}]}})]));"
        row = public_equipment_view(frozen_view([personal_public_input()]))["members"][0]
        for member in self.node(script, row):
            self.assertEqual("合成测试轻剑", member["weapon_name"])
            self.assertEqual(4, member["weapon_quality"])
            self.assertTrue(member["weapon_checked"])
            self.assertFalse(member["teammates_checked"])
            self.assertEqual([], member["teammates"])


class PersonalFrozenViewTests(unittest.IsolatedAsyncioTestCase):
    def service(self, rows, scope, now):
        from src.services.jx3.jjc_ranking_equipment_view import JjcRankingEquipmentViewService
        from tests.test_jjc_ranking_equipment_view import FakeIdentities, FakeInspect, FakeSnapshots, FakeStats
        identities, inspect, snapshots = FakeIdentities([]), FakeInspect(), FakeSnapshots()
        stats = FakeStats()
        service = JjcRankingEquipmentViewService(stats_repo=stats, identity_repo=identities,
            inspect_repo=inspect, snapshot_repo=snapshots, scope=scope, clock=lambda: now)
        self.addAsyncCleanup(service.close)
        return service, identities, inspect, snapshots, stats

    async def test_personal_frozen_and_hot_dynamic_read_never_read_numeric_bindings_or_team_snapshots(self):
        row, scope, now, anchor = complete_personal_fixture()
        original = deepcopy(row)
        service, identities, inspect, snapshots, stats = self.service([row], scope, now)
        frozen = await service.build_frozen_view(timestamp=anchor, members=[row])
        self.assertIs(validate_equipment_view(frozen), frozen)
        self.assertEqual(original["local_win_packet"], frozen["members"][0]["local_win_packet"])
        self.assertEqual(original, row)
        stats.context = {"timestamp": anchor, "scope": scope, "member_revision": frozen["member_revision"],
            "frozen_source": "local_win_v2", "members": frozen["members"], "frozen_view": frozen,
            "ranking_display_kind": "current", "complete": True}
        stats.latest_timestamp = anchor
        identities.error = AssertionError("a personal packet cannot ask for a current identity")
        for _ in range(2):
            dynamic = await service.read_dynamic_view(timestamp=anchor,
                expected_member_revision=frozen["member_revision"], expected_frozen_source="local_win_v2")
            self.assertTrue(dynamic["overlay_enabled"])
            member = dynamic["view"]["members"][0]
            self.assertEqual("本人合成紫武", member["local_win_packet"]["weapon_name"])
            self.assertEqual(original["kungfu_history_evidence"]["observed_at"], member["kungfu_history_evidence"]["observed_at"])
            self.assertNotIn("ranking_personal_history_evidence", member)
            self.assertEqual([], member["local_win_packet"]["teammates"])
        self.assertEqual([], identities.calls)
        self.assertEqual([], inspect.calls)
        self.assertEqual([], snapshots.calls)

    async def test_mixed_view_keeps_normal_binding_selection_and_team_while_personal_stays_frozen(self):
        from tests.jjc_equipment_fixtures import frozen_member, match_doc, TARGET_GLOBAL_ID
        from tests.test_jjc_ranking_equipment_view import FakeIdentities
        row, scope, now, anchor = complete_personal_fixture()
        normal = frozen_member(2, global_id=TARGET_GLOBAL_ID)
        service, _, inspect, _, _ = self.service([row, normal], scope, now)
        identities = FakeIdentities([normal])
        service.identity_repo = identities
        doc = match_doc(90, when=scope["season_start"]+100)
        doc["data"]["detail"]["season_id"] = scope["season_id"]
        inspect.rows = [doc]
        frozen = await service.build_frozen_view(timestamp=anchor, members=[row, normal])
        self.assertIs(validate_equipment_view(frozen), frozen)
        self.assertEqual(row["local_win_packet"], frozen["members"][0]["local_win_packet"])
        packet = frozen["members"][1]["local_win_packet"]
        self.assertEqual("local_win_v2", packet["source"])
        self.assertEqual("purple", packet["equipment_state"])
        self.assertEqual(2, len(packet["teammates"]))
        self.assertTrue(packet["team_ready"])
        self.assertTrue(all(call == [normal["identity_id"]] for call in identities.calls))
        self.assertEqual([TARGET_GLOBAL_ID], inspect.calls[0]["global_ids"])

    async def test_invalid_personal_claim_fails_without_falling_through_to_normal_equipment(self):
        from src.services.jx3.jjc_ranking_equipment_view import EquipmentViewError
        row, scope, now, anchor = complete_personal_fixture()
        row["local_win_packet"]["teammates"] = [{"role_name": "must-never-load"}]
        service, identities, inspect, snapshots, _ = self.service([row], scope, now)
        with self.assertRaises(EquipmentViewError):
            await service.build_frozen_view(timestamp=anchor, members=[row])
        self.assertEqual([], identities.calls)
        self.assertEqual([], inspect.calls)
        self.assertEqual([], snapshots.calls)

    async def test_latest_personal_unknown_weapon_stays_unknown_despite_old_legacy_weapon(self):
        from src.domain.jjc_personal_history import personal_binding_revision
        from tests.test_jjc_ranking_personal_history import make_personal_member, SCOPE, NOW, ANCHOR
        row = make_personal_member()
        row.update(weapon_name="烂柯", weapon_quality=5, weapon_icon="https://example.invalid/old.png")
        row["binding_revision"] = personal_binding_revision(row, SCOPE)
        service, _, inspect, _, _ = self.service([row], SCOPE, NOW)
        frozen = await service.build_frozen_view(timestamp=ANCHOR, members=[row])
        stats = equipment_view_statistics(public_equipment_view(frozen))["top_50"]
        self.assertEqual(1, stats["equipment_metrics"]["U"])
        self.assertEqual(0, stats["equipment_metrics"]["L"])
        self.assertEqual([], stats["purple_ranks"] if "purple_ranks" in stats else frozen["ranges"]["top_50"]["purple_ranks"])
        self.assertIsNone(stats["healer"]["members"]["灵素"][0]["weapon_name"])
        self.assertEqual([], inspect.calls)

    async def test_legacy_context_keeps_personal_proof_and_packet_in_its_narrow_projection(self):
        from src.storage.mongo_repos.jjc_ranking_stats_repo import JjcRankingStatsRepo
        row, scope, now, anchor = complete_personal_fixture()
        summary = {"timestamp": anchor, "schema_version": 1, "current_season": scope["season_id"],
            "ranking_display_kind": "current", "kungfu_cache_scope": scope,
            "kungfu_statistics": {"top_50": {"total_players": 1}}}
        cursor = MagicMock()
        cursor.max_time_ms.return_value = cursor
        cursor.to_list = AsyncMock(return_value=[{"lane": "healer", "kungfu": "灵素", "members": [row]}])
        details = SimpleNamespace(find=MagicMock(return_value=cursor))
        db = SimpleNamespace(jjc_ranking_stat_summaries=SimpleNamespace(find_one=AsyncMock(return_value=summary)),
            jjc_ranking_stat_details=details)
        context = await JjcRankingStatsRepo(db=db).load_frozen_equipment_context(anchor)
        self.assertTrue(context["complete"])
        self.assertEqual(row["ranking_personal_history_evidence"], context["members"][0]["ranking_personal_history_evidence"])
        self.assertEqual(row["local_win_packet"], context["members"][0]["local_win_packet"])
        self.assertEqual(row["binding_revision"], context["members"][0]["binding_revision"])
        projection = details.find.call_args.args[1]
        self.assertEqual(1, projection["members.ranking_personal_history_evidence"])
        self.assertEqual(1, projection["members.local_win_packet"])

    def test_schema_binds_private_personal_proof_packet_and_binding_without_changing_old_contract(self):
        row, scope, now, anchor = complete_personal_fixture()
        def snapshot(member):
            return aggregate_equipment_view(timestamp=anchor, scope=scope, members=[member],
                checked_at=now, completed_at=now, member_revision=ranking_member_revision(scope, [member]))
        original = snapshot(row)
        self.assertIs(validate_equipment_view(original), original)
        for mutate in (
            lambda item: item.pop("ranking_personal_history_evidence"),
            lambda item: item["local_win_packet"].update(weapon_name="other-person-weapon"),
            lambda item: item.update(binding_revision="forged-current-binding"),
            lambda item: item.update(global_id="700000000000000001"),
            lambda item: item["local_win_packet"].update(source="local_win_v2"),
        ):
            bad = deepcopy(row)
            mutate(bad)
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                validate_equipment_view(snapshot(bad))

    def test_personal_bootstrap_and_omit_statistics_use_same_frozen_public_source(self):
        from src.services.jx3.jjc_ranking_equipment_view import JjcRankingEquipmentViewService
        row, scope, now, anchor = complete_personal_fixture()
        frozen = aggregate_equipment_view(timestamp=anchor, scope=scope, members=[row],
            checked_at=now, completed_at=now, member_revision=ranking_member_revision(scope, [row]))
        context = {"summary": {"kungfu_statistics": {"top_50": {"classification_coverage": 0}}},
            "frozen_view": frozen, "scope": scope, "member_revision": frozen["member_revision"],
            "frozen_source": "local_win_v2", "members": [row], "complete": True,
            "ranking_display_kind": "current"}
        full = JjcRankingEquipmentViewService._project_frozen_payload(anchor, context, None, False, [])
        lean = JjcRankingEquipmentViewService._project_frozen_payload(anchor, context, None, True, [])
        self.assertEqual(full["equipment_view"], lean["equipment_view"])
        self.assertNotIn("kungfu_statistics", lean)
        stats = full["kungfu_statistics"]["top_50"]
        self.assertEqual(1, stats["kungfu_cache"]["personal_history"])
        self.assertEqual(1, stats["classification_coverage"])
        self.assertEqual(0, stats["kungfu_cache"]["coverage"])
        text = json.dumps(lean, ensure_ascii=False)
        self.assertNotIn("SK01-FIXTURE", text)
        self.assertNotIn("fixture-account", text)

    async def test_v1_detail_and_flat_apis_share_private_personal_packet_boundary(self):
        router = importlib.import_module("src.api.routers.jjc_ranking_stats")
        row, _, _, _ = complete_personal_fixture()
        before = deepcopy(row)
        repo = SimpleNamespace(load_detail=AsyncMock(return_value={"members": [row]}),
            list_flat_members=AsyncMock(return_value={"items": [row], "total": 1}))
        with patch.object(router, "JjcRankingStatsRepo", return_value=repo), \
             patch.object(router, "_equipment_mode", new=AsyncMock(return_value=False)):
            detail = await router.get_ranking_stats_details(timestamp="123", range_key="top_50",
                lane="healer", kungfu="灵素", equipment_contract=None, expected_view_revision=None)
            flat = await router.get_ranking_stats_flat_members(timestamp="123", range_key="top_50",
                equipment_contract=None, expected_view_revision=None)
        for member in (detail["data"]["members"][0], flat["data"]["items"][0]):
            self.assertEqual("personal_history_v1", member["local_win_packet"]["source"])
            self.assertEqual("本人合成紫武", member["weapon_name"])
            self.assertEqual([], member["teammates"])
            self.assertEqual([], member["local_win_packet"]["teammates"])
            self.assertNotIn("ranking_personal_history_evidence", member)
            public = json.dumps(member, ensure_ascii=False)
            self.assertNotIn("SK01-FIXTURE", public)
            self.assertNotIn("fixture-account", public)
        self.assertEqual(before, row)
