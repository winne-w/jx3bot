"""Local-history classifications survive public projection and equipment changes."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from src.services.jx3.jjc_ranking_equipment import (
    aggregate_equipment_view, apply_revocations, equipment_view_statistics,
    public_equipment_view,
)
from src.utils.jjc_equipment_schema import (
    content_revision, equipment_view_revision, ranking_member_revision, validate_equipment_view,
)
from tests.jjc_equipment_fixtures import (
    CHECKED_AT, SCOPE, TIMESTAMP, equipped_member,
)


def history_member(rank=1):
    row = equipped_member(rank)
    row.update(found=True, classification_metadata_version=1,
               kungfu="山居剑意", kungfu_id=10145, lane="dps",
               kungfu_source="local_match_history", kungfu_freshness="local_history",
               kungfu_acquisition="local", kungfu_verified_at=None,
               kungfu_publish_version=None, kungfu_fallback_reason="expired",
               ranking_identity_evidence={"source_locator": {"private": "locator"},
                                          "canonical_identity_id": "private-id"},
               kungfu_history_evidence={"algorithm": "recent_wins_v1", "algorithm_version": 1,
                   "scope": deepcopy(SCOPE),
                   "window_start": SCOPE["season_start"], "window_end": CHECKED_AT,
                   "observed_at": CHECKED_AT-300, "evaluated_at": CHECKED_AT,
                   "sample_count": 3, "winning_count": 3,
                   "match_ids": [101, 102, 103], "global_id": row["global_id"],
                   "raw": {"private": True}})
    return row


def view(members):
    return aggregate_equipment_view(timestamp=TIMESTAMP, scope=deepcopy(SCOPE),
        members=members, checked_at=CHECKED_AT, completed_at=CHECKED_AT+.1,
        member_revision=ranking_member_revision(SCOPE, members))


def partial_history_member(rank=1, partial_ids=(101,)):
    row = history_member(rank)
    row["kungfu_history_evidence"].update(algorithm="recent_wins_v2", algorithm_version=2,
        partial_roster_count=len(partial_ids), partial_roster_match_ids=list(partial_ids))
    return row


class LocalHistoryPublicViewTests(unittest.TestCase):
    def test_v1_history_reader_and_public_projection_keep_legacy_evidence_unchanged(self):
        original = history_member()
        before = deepcopy(original)
        snapshot = view([original])
        member_revision = snapshot["member_revision"]
        self.assertIs(validate_equipment_view(snapshot), snapshot)
        public = public_equipment_view(snapshot)["members"][0]["kungfu_history_evidence"]
        self.assertEqual("recent_wins_v1", public["algorithm"])
        self.assertNotIn("partial_roster_count", public)
        self.assertNotIn("partial_roster_match_ids", public)
        self.assertEqual(before, original)
        self.assertEqual(member_revision, ranking_member_revision(SCOPE, [original]))

    def test_v1_missing_version_remains_readable_but_explicit_wrong_versions_are_rejected(self):
        row = history_member()
        row["kungfu_history_evidence"].pop("algorithm_version")
        candidate = view([row])
        self.assertIs(validate_equipment_view(candidate), candidate)
        public = public_equipment_view(candidate)["members"][0]["kungfu_history_evidence"]
        self.assertNotIn("algorithm_version", public)
        self.assertNotIn("partial_roster_count", public)
        for version in (True, "1", 1.0, 2, None):
            row = history_member()
            row["kungfu_history_evidence"]["algorithm_version"] = version
            with self.subTest(version=version), self.assertRaises(ValueError):
                validate_equipment_view(view([row]))

    def test_v2_history_reader_and_public_projection_preserve_bounded_partial_metadata(self):
        for partial_ids in ((), (101,), (101, 102, 103)):
            row = partial_history_member(partial_ids=partial_ids)
            snapshot = view([row])
            self.assertIs(validate_equipment_view(snapshot), snapshot)
            public = public_equipment_view(snapshot)["members"][0]["kungfu_history_evidence"]
            self.assertEqual("recent_wins_v2", public["algorithm"])
            self.assertEqual(2, public["algorithm_version"])
            self.assertEqual(len(partial_ids), public["partial_roster_count"])
            self.assertEqual(list(map(str, partial_ids)), public["partial_roster_match_ids"])
            self.assertNotIn("global_id", public)
            self.assertNotIn("raw", public)

    def test_v2_history_reader_rejects_malformed_partial_metadata_and_version(self):
        invalid = [
            {"partial_roster_count": value} for value in (True, "1", 1.0, -1, 4, None)
        ] + [
            {"partial_roster_match_ids": value}
            for value in (None, "101", [], [101, 101], [999], [True], [1.0])
        ] + [
            {"algorithm_version": value} for value in (True, "2", 1, 3, None)
        ] + [{"algorithm": "recent_wins_v3"},
             {"partial_roster_count": 2, "partial_roster_match_ids": [101, "101"]},
             {"partial_roster_count": 2, "partial_roster_match_ids": [101, 999]}]
        for changes in invalid:
            row = partial_history_member()
            row["kungfu_history_evidence"].update(changes)
            candidate = view([row])
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_equipment_view(candidate)
        for field in ("partial_roster_count", "partial_roster_match_ids"):
            row = partial_history_member()
            row["kungfu_history_evidence"].pop(field)
            with self.subTest(missing=field), self.assertRaises(ValueError):
                validate_equipment_view(view([row]))

    def test_v2_partial_metadata_is_bound_by_existing_revisions(self):
        before = view([partial_history_member()])
        after = view([partial_history_member(partial_ids=(102,))])
        self.assertNotEqual(before["member_revision"], after["member_revision"])
        self.assertNotEqual(before["equipment_view_revision"], after["equipment_view_revision"])
        candidate = deepcopy(before)
        candidate["members"][0]["kungfu_history_evidence"]["partial_roster_match_ids"] = [102]
        candidate["equipment_view_revision"] = equipment_view_revision(candidate)
        with self.assertRaisesRegex(ValueError, "classification_revision"):
            validate_equipment_view(candidate)

    def test_v2_partial_evidence_survives_bootstrap_omit_statistics_and_revocation(self):
        from src.services.jx3.jjc_ranking_equipment_view import JjcRankingEquipmentViewService
        snapshot = view([partial_history_member()])
        member = snapshot["members"][0]
        revoked = apply_revocations(snapshot, [{"timestamp": TIMESTAMP, "scope": SCOPE,
            "member_revision": snapshot["member_revision"], "binding_revision": member.get("binding_revision"),
            "rank": 1, "reason": "binding_invalid", "confirmed_at": CHECKED_AT+1}])
        for frozen in (snapshot, revoked):
            context = {"summary": {}, "frozen_source": "local_win_v2", "complete": True,
                "frozen_view": frozen, "member_revision": frozen["member_revision"], "scope": SCOPE,
                "ranking_display_kind": "current", "members": frozen["members"]}
            for omit in (False, True):
                payload = JjcRankingEquipmentViewService._project_frozen_payload(TIMESTAMP, context, None, omit, [])
                public = payload["equipment_view"]["members"][0]
                self.assertEqual(1, public["kungfu_history_evidence"]["partial_roster_count"])
                self.assertEqual(["101"], public["kungfu_history_evidence"]["partial_roster_match_ids"])
                self.assertEqual("山居剑意", public["kungfu"])
                self.assertNotIn("ranking_identity_evidence", public)
                if frozen is revoked:
                    self.assertEqual("unknown", public["local_win_packet"]["equipment_state"])
                    self.assertIsNone(public["local_win_packet"]["match_id"])

    def test_public_projection_retains_only_history_display_evidence(self):
        original = history_member()
        snapshot = view([original])
        before = deepcopy(snapshot)
        public = public_equipment_view(snapshot)
        row = public["members"][0]
        self.assertEqual("local_history", row["kungfu_freshness"])
        self.assertEqual("local_match_history", row["kungfu_source"])
        self.assertEqual(CHECKED_AT-300, row["kungfu_history_evidence"]["observed_at"])
        self.assertEqual(["101", "102", "103"], row["kungfu_history_evidence"]["match_ids"])
        self.assertNotIn("ranking_identity_evidence", row)
        self.assertNotIn("global_id", row["kungfu_history_evidence"])
        self.assertNotIn("raw", row["kungfu_history_evidence"])
        self.assertEqual(before, snapshot)

    def test_public_statistics_have_distinct_cache_and_classification_coverage(self):
        rows = [history_member(i) for i in range(1, 5)]
        rows[0].update(kungfu_freshness="fresh", kungfu_source="indicator")
        rows[1].update(kungfu_freshness="stale", kungfu_source="indicator")
        rows[3].update(found=False, kungfu=None, kungfu_id=None, lane="unknown",
                       kungfu_freshness="unknown", kungfu_source=None)
        stats = equipment_view_statistics(public_equipment_view(view(rows)))["top_50"]
        cache = stats["kungfu_cache"]
        self.assertEqual([1, 1, 1, 1], [cache[k] for k in ("fresh", "stale", "local_history", "unknown")])
        self.assertEqual(4, sum(cache[k] for k in ("fresh", "stale", "local_history", "unknown")))
        self.assertEqual(.5, cache["coverage"])
        self.assertEqual(.75, stats["classification_coverage"])
        self.assertEqual(.75, cache["classification_coverage"])

    def test_bootstrap_and_omit_statistics_use_the_same_public_source(self):
        from src.services.jx3.jjc_ranking_equipment_view import JjcRankingEquipmentViewService
        snapshot = view([history_member()])
        context = {"summary": {"kungfu_statistics": {"top_50": {"classification_coverage": 0}}},
            "frozen_source": "local_win_v2", "complete": True, "frozen_view": snapshot,
            "member_revision": snapshot["member_revision"], "scope": SCOPE,
            "ranking_display_kind": "current", "members": snapshot["members"]}
        full = JjcRankingEquipmentViewService._project_frozen_payload(TIMESTAMP, context, None, False, [])
        lean = JjcRankingEquipmentViewService._project_frozen_payload(TIMESTAMP, context, None, True, [])
        self.assertEqual(1, full["kungfu_statistics"]["top_50"]["classification_coverage"])
        self.assertEqual(1, full["kungfu_statistics"]["top_50"]["kungfu_cache"]["local_history"])
        self.assertNotIn("kungfu_statistics", lean)
        self.assertEqual(full["equipment_view"], lean["equipment_view"])
        self.assertEqual("local_history", lean["equipment_view"]["members"][0]["kungfu_freshness"])
        self.assertNotIn("ranking_identity_evidence", lean["equipment_view"]["members"][0])

    def test_legacy_known_members_without_freshness_are_not_invented_fresh(self):
        row = equipped_member(1)
        row.update(found=True, kungfu="山居剑意", kungfu_id=10145, lane="dps")
        row.pop("kungfu_freshness", None)
        stats = equipment_view_statistics(public_equipment_view(view([row])))["top_50"]
        self.assertIsNone(stats["kungfu_cache"]["coverage"])
        self.assertEqual(0, stats["kungfu_cache"]["fresh"])
        self.assertEqual(0, stats["kungfu_cache"]["unknown"])
        self.assertEqual(1, stats["classification_coverage"])

    def test_equipment_revocation_preserves_frozen_history_classification(self):
        snapshot = view([history_member()])
        row = snapshot["members"][0]
        result = apply_revocations(snapshot, [{"timestamp": TIMESTAMP, "scope": SCOPE,
            "member_revision": snapshot["member_revision"], "binding_revision": row.get("binding_revision"),
            "rank": 1, "reason": "binding_invalid", "confirmed_at": CHECKED_AT+1}])
        public = public_equipment_view(result)
        self.assertEqual("山居剑意", public["members"][0]["kungfu"])
        self.assertEqual("local_history", public["members"][0]["kungfu_freshness"])
        stats = equipment_view_statistics(public)["top_50"]
        self.assertEqual(1, stats["kungfu_cache"]["local_history"])
        self.assertEqual(1, stats["equipment_metrics"]["U"])

    def test_old_member_revision_does_not_gain_missing_or_old_source_fields(self):
        row = equipped_member(1)
        row.update(kungfu_freshness="fresh", kungfu_source="indicator")
        baseline = ("rank", "name", "server", "score", "kungfu", "kungfu_id", "lane",
                    "global_id", "display_identity_id", "identity_id", "display_locator")
        expected = content_revision({"scope": SCOPE,
            "members": [{key: row.get(key) for key in baseline}]})
        self.assertEqual(expected, ranking_member_revision(SCOPE, [row]))

    def test_new_classification_source_and_evidence_change_member_revision(self):
        row = history_member()
        first = ranking_member_revision(SCOPE, [row])
        row["kungfu_history_evidence"]["observed_at"] -= 1
        self.assertNotEqual(first, ranking_member_revision(SCOPE, [row]))
        row = equipped_member(1)
        row.update(classification_metadata_version=1, kungfu_freshness="fresh")
        first = ranking_member_revision(SCOPE, [row])
        row["kungfu_freshness"] = "stale"
        self.assertNotEqual(first, ranking_member_revision(SCOPE, [row]))

    def test_history_schema_rejects_false_source_and_out_of_window_observation(self):
        original = view([history_member()])
        self.assertIs(validate_equipment_view(original), original)
        for mutate in (
            lambda row: row.update(kungfu_source="indicator"),
            lambda row: row["kungfu_history_evidence"].update(observed_at=CHECKED_AT+1),
            lambda row: row["kungfu_history_evidence"].update(sample_count=2),
            lambda row: row["kungfu_history_evidence"].update(match_ids=list(range(1, 12))),
        ):
            candidate = deepcopy(original)
            mutate(candidate["members"][0])
            candidate["member_revision"] = ranking_member_revision(SCOPE, candidate["members"])
            candidate["equipment_view_revision"] = equipment_view_revision(candidate)
            with self.assertRaises(ValueError):
                validate_equipment_view(candidate)

    def test_schema_binds_new_classification_evidence_to_member_revision(self):
        candidate = view([history_member()])
        candidate["members"][0]["ranking_identity_evidence"]["input_revision"] = "changed"
        candidate["equipment_view_revision"] = equipment_view_revision(candidate)
        with self.assertRaisesRegex(ValueError, "classification_revision"):
            validate_equipment_view(candidate)

    def test_frontend_coverage_and_history_observation_copy(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node required for frontend contract")
        content = Path("public/jjc-ranking-stats.html").read_text(encoding="utf-8")
        self.assertEqual(content, Path("public/index.html").read_text(encoding="utf-8"))
        source = "function renderKungfuCoverage(" + content.split("function renderKungfuCoverage(", 1)[1].split("function renderRangeCard(", 1)[0]
        label = "function renderKungfuHistoryLabel(" + content.split("function renderKungfuHistoryLabel(", 1)[1].split("function resolveRankingKungfuIconId(", 1)[0]
        script = "function formatTime(value) { return 'at:' + value; }\n" + source + label
        script += "\nconsole.log(JSON.stringify([renderKungfuCoverage({equipment_source:'local_win_v2',kungfu_cache:{coverage:.5,local_history:1,unknown:1},classification_coverage:.75}),renderKungfuHistoryLabel({kungfu_freshness:'local_history',kungfu_history_evidence:{observed_at:123,sample_count:3}})]));"
        result = subprocess.run([node, "-e", script], check=True, capture_output=True, text=True)
        coverage, history = json.loads(result.stdout)
        self.assertIn("心法覆盖 75.0%", coverage)
        self.assertIn("缓存覆盖 50.0%", coverage)
        self.assertIn("本地推断 1", coverage)
        self.assertIn("本地历史推断", history)
        self.assertIn("at:123", history)

    def test_frontend_history_label_shows_partial_count_and_preserves_v1_copy(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node required for frontend contract")
        content = Path("public/jjc-ranking-stats.html").read_text(encoding="utf-8")
        self.assertEqual(content, Path("public/index.html").read_text(encoding="utf-8"))
        source = "function renderKungfuHistoryLabel(" + content.split("function renderKungfuHistoryLabel(", 1)[1].split("function resolveRankingKungfuIconId(", 1)[0]
        rows = [public_equipment_view(view([partial_history_member()]))["members"][0],
                public_equipment_view(view([partial_history_member(partial_ids=())]))["members"][0],
                public_equipment_view(view([history_member()]))["members"][0]]
        for value in (True, "1", 1.5, -1, 4):
            row = deepcopy(rows[0])
            row["kungfu_history_evidence"]["partial_roster_count"] = value
            rows.append(row)
        script = "function formatTime(value) { return 'at:' + value; }\n" + source
        script += "\nconsole.log(JSON.stringify(" + json.dumps(rows) + ".map(renderKungfuHistoryLabel)));"
        result = subprocess.run([node, "-e", script], check=True, capture_output=True, text=True)
        labels = json.loads(result.stdout)
        self.assertIn("含1场阵容资料不齐", labels[0])
        self.assertIn("3场胜局", labels[0])
        self.assertIn("at:" + str(CHECKED_AT-300), labels[0])
        for label in labels[1:]:
            self.assertNotIn("阵容资料不齐", label)

    def test_qq_coverage_names_local_inference_without_freshening_match_time(self):
        from src.renderers.jx3.jjc_ranking import _coverage_label
        stats = equipment_view_statistics(public_equipment_view(view([history_member()])))["top_50"]
        label = _coverage_label(stats)
        self.assertIn("心法覆盖 100.0%", label)
        self.assertIn("缓存覆盖 0.0%", label)
        self.assertIn("本地历史推断 1", label)
        self.assertIn("最近样本", label)

    def test_dynamic_frontend_statistics_preserve_four_states_and_filtered_denominator(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node required for dynamic frontend contract")
        rows = [history_member(i) for i in range(1, 5)]
        rows[0].update(kungfu_freshness="fresh", kungfu_source="indicator")
        rows[1].update(kungfu_freshness="stale", kungfu_source="indicator")
        rows[3].update(found=False, kungfu=None, kungfu_id=None, lane="unknown",
                       kungfu_freshness="unknown", kungfu_source=None)
        rows[1]["local_win_packet"]["equipment_state"] = "legendary"
        public = public_equipment_view(view(rows))
        source = """
const fs=require('fs'),api=require(process.argv[1]);
const view=JSON.parse(fs.readFileSync(0,'utf8'));
console.log(JSON.stringify({all:api.equipmentStatistics(view).top_50,
 purple:api.equipmentStatistics(view,'purple').top_50}));
"""
        result = subprocess.run([node, "-e", source, str(Path("public/jjc-equipment-view.js").resolve())],
            input=json.dumps(public), check=True, capture_output=True, text=True)
        data = json.loads(result.stdout)
        expected = equipment_view_statistics(public)["top_50"]
        self.assertEqual(expected["kungfu_cache"], data["all"]["kungfu_cache"])
        self.assertEqual(.75, data["all"]["classification_coverage"])
        self.assertEqual(3, data["purple"]["kungfu_cache"]["total"])
        self.assertEqual(1/3, data["purple"]["kungfu_cache"]["coverage"])
        self.assertEqual(2/3, data["purple"]["classification_coverage"])


class LocalHistoryUnboundViewTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_display_binding_keeps_verified_kungfu_and_unknown_equipment(self):
        from src.services.jx3.jjc_ranking_equipment_view import JjcRankingEquipmentViewService
        from tests.test_jjc_ranking_equipment_view import (
            FakeIdentities, FakeInspect, FakeSnapshots, FakeStats,
        )
        row = history_member()
        row.pop("display_identity_id", None)
        row.pop("identity_id", None)
        inspect, snapshots = FakeInspect(), FakeSnapshots()
        service = JjcRankingEquipmentViewService(stats_repo=FakeStats(row),
            identity_repo=FakeIdentities([]), inspect_repo=inspect,
            snapshot_repo=snapshots, scope=SCOPE, clock=lambda: CHECKED_AT)
        try:
            frozen = await service.build_frozen_view(timestamp=TIMESTAMP, members=[row])
            self.assertIs(validate_equipment_view(frozen), frozen)
            public = public_equipment_view(frozen)
            self.assertEqual("local_history", public["members"][0]["kungfu_freshness"])
            self.assertEqual("山居剑意", public["members"][0]["kungfu"])
            self.assertIsNone(public["members"][0]["local_win_packet"])
            stats = equipment_view_statistics(public)["top_50"]
            self.assertEqual(1, stats["kungfu_cache"]["local_history"])
            self.assertEqual(1, stats["equipment_metrics"]["U"])
            self.assertEqual([], inspect.calls)
            self.assertEqual([], snapshots.calls)
        finally:
            await service.close()


if __name__ == "__main__":
    unittest.main()
