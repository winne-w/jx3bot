"""Personal ranking histories never grant a numeric identity or write authority."""
import asyncio
import copy
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from src.domain.jjc_personal_history import (digest, ranking_personal_provenance,
    is_personal_history_member, validate_personal_member, personal_binding_revision)
from src.services.jx3.jjc_ranking_personal_history import RankingPersonalHistoryService
from src.storage.mongo_repos.jjc_ranking_personal_history_repo import JjcRankingPersonalHistoryRepo
from src.domain.snapshots import build_equipment_snapshot
from tests.test_jjc_ranking_history_repo import Collection, document, GID, SCOPE, ANCHOR


NOW = 30000
ACCOUNT = "fixture-account"


def raw_row():
    return {"rankNum": 1, "score": 2500, "globalId": "SK01-FIXTURE-ORIGINAL",
            "personId": ACCOUNT, "personInfo": {"gameGlobalRoleId": "SK01-FIXTURE-ORIGINAL",
            "gameRoleId": "101", "roleName": "旧名", "server": "旧服", "zone": "电信区",
            "person": {"id": ACCOUNT}}}


def member():
    return {"rank": 1, "score": 2500, "name": "旧名", "server": "旧服", "zone": "电信区",
            "game_role_id": "101", "global_id": None}


def history_rows():
    return [{"match_id": 20-i, "start_time": 19000-i, "won": True, "kungfu": "lingsu",
             "pvp_type": 3, "server": "旧服", "zone": "电信区", "total_mmr": 2500-i,
             "global_role_id": "SK01-CHANGING-MATCH{}".format(i)} for i in range(10)]


def unknown_packet(latest=None):
    latest = latest or {"match_id": 20, "match_time": 19000, "kungfu_id": 10626}
    return {"source": "personal_history_v1", "match_id": latest["match_id"],
            "match_time": latest["match_time"], "self_kungfu_id": latest["kungfu_id"],
            "self_icon_id": latest["kungfu_id"], "team_ready": False, "teammates": [],
            "equipment_state": "unknown", "weapon_name": None, "weapon_quality": None,
            "weapon_icon": None, "missing_reasons": {"weapon": "weapon_missing"}}


def make_personal_member():
    """Sanitized complete frozen contract shared with consumer tests."""
    row = member()
    row.pop("global_id")
    latest = {"match_id": 20, "match_time": 19000, "kungfu_id": 10626,
              "server": "旧服", "zone": "电信区", "total_mmr": 2500, "won": True}
    packet = unknown_packet(latest)
    source_member = dict(row)
    evidence = {"algorithm": "personal_recent_wins_v1", "algorithm_version": 1,
        "scope": copy.deepcopy(SCOPE), "window_start": SCOPE["season_start"], "window_end": ANCHOR,
        "match_ids": list(range(20, 10, -1)), "sample_count": 10, "winning_count": 10,
        "observed_at": 19000, "observed_from": NOW, "observed_to": NOW,
        "evaluated_at": NOW, "fingerprint": "a" * 64}
    row.update(found=True, kungfu="灵素", kungfu_id=10626, lane="healer",
        kungfu_source="ranking_personal_history", kungfu_selected_source="ranking_personal_history",
        kungfu_freshness="personal_history", kungfu_acquisition="history", kungfu_verified_at=None,
        kungfu_publish_version=None, classification_metadata_version=1,
        local_win_packet=packet, kungfu_history_evidence=evidence,
        ranking_personal_history_evidence={"schema_version": 1, "source": "ranking_personal_history",
            "read_only": True, "scope": copy.deepcopy(SCOPE), "anchor": ANCHOR,
            "provenance": ranking_personal_provenance(raw_row(), 48), "source_member": source_member,
            "observed_from": NOW, "observed_to": NOW, "evaluated_at": NOW,
            "fingerprint": "a" * 64, "latest_win": latest, "packet_digest": digest(packet)})
    return row


class DomainTests(unittest.TestCase):
    def test_same_row_fields_and_namespaces(self):
        p = ranking_personal_provenance(raw_row(), 48)
        self.assertEqual(p["history_sk01"], raw_row()["globalId"])
        for field in ("globalId", "personId"):
            bad = raw_row(); bad[field] = "different"
            with self.assertRaises(ValueError): ranking_personal_provenance(bad, 48)
        bad = raw_row(); bad["globalId"] = GID
        with self.assertRaises(ValueError): ranking_personal_provenance(bad, 48)

    def test_valid_fixture_and_bound_packet_revision(self):
        row = make_personal_member()
        self.assertTrue(is_personal_history_member(row))
        validate_personal_member(row, SCOPE, NOW)
        revision = personal_binding_revision(row, SCOPE)
        self.assertEqual(len(revision), 64)
        row["local_win_packet"]["teammates"] = [{}]
        with self.assertRaises(ValueError): validate_personal_member(row, SCOPE, NOW)

    def test_proof_and_numeric_authority_tampering_is_rejected(self):
        for field, value in (("global_id", GID), ("display_identity_id", "id"),
                             ("ranking_identity_evidence", {"global_id": GID})):
            row = make_personal_member(); row[field] = value
            with self.assertRaises(ValueError): validate_personal_member(row, SCOPE, NOW)
        row = make_personal_member(); row["ranking_personal_history_evidence"]["anchor"] += 1
        with self.assertRaises(ValueError): validate_personal_member(row, SCOPE, NOW)

    def test_nested_schema_and_packet_digest_tampering_are_rejected(self):
        def bad_packet(row): row["local_win_packet"]["weapon_name"] = "unverified"
        def bad_samples(row): row["kungfu_history_evidence"]["winning_count"] = 5
        def bad_scope(row): row["ranking_personal_history_evidence"]["scope"]["pvp_type"] = True
        def bad_time(row): row["ranking_personal_history_evidence"]["observed_to"] = NOW+1
        def extra_global(row): row["kungfu_history_evidence"]["global_id"] = GID
        def bad_version(row): row["classification_metadata_version"] = True
        for mutate in (bad_packet, bad_samples, bad_scope, bad_time, extra_global, bad_version):
            row = make_personal_member(); mutate(row)
            with self.subTest(mutate=mutate.__name__):
                with self.assertRaises(ValueError): validate_personal_member(row, SCOPE, NOW)


class FakeRepo:
    async def read_self_weapon(self, provenance, latest_win, scope, anchor):
        return {"status": "unknown", "reason": "weapon_missing", "fingerprint": "b" * 64,
                "packet": unknown_packet(latest_win)}


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_two_observations_classify_without_numeric_identity(self):
        request = AsyncMock(return_value={"code": 0, "data": history_rows()})
        result = await RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW).resolve(
            member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR)
        self.assertIs(result["found"], True)
        self.assertEqual(request.await_count, 2)
        self.assertEqual(request.call_args.args, ("history", {
            "global_role_id": "SK01-FIXTURE-ORIGINAL", "size": 50, "cursor": 0}))
        self.assertNotIn("global_id", result)
        self.assertNotIn("ranking_identity_evidence", result)
        validate_personal_member(result, SCOPE, NOW)

    async def test_bad_prefix_is_not_skipped_or_completed_from_eleventh_win(self):
        for mutate in (lambda h: h[0].update(won="true"), lambda h: h[0].update(kungfu="unknown"),
                       lambda h: h[0].update(pvp_type=2), lambda h: h[1].update(match_id=h[0]["match_id"])):
            rows = history_rows(); mutate(rows)
            request = AsyncMock(return_value={"code": 0, "data": rows})
            result = await RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW).resolve(
                member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR)
            self.assertIs(result["found"], False)
            self.assertEqual(request.await_count, 1)

    async def test_incomplete_page_and_changed_second_observation_are_unknown(self):
        for rows in (history_rows()[:5],):
            request = AsyncMock(return_value={"code": 0, "data": rows})
            result = await RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW).resolve(
                member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR)
            self.assertEqual(result["reason"], "personal_history_scan_incomplete")
        first, second = history_rows(), history_rows(); second[0]["kungfu"] = "butian"
        request = AsyncMock(side_effect=[{"code": 0, "data": first}, {"code": 0, "data": second}])
        result = await RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW).resolve(
            member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "personal_history_changed")

    async def test_auth_and_budget_stop_without_further_calls(self):
        for response in ({"code": 403}, {"code": 0, "status_code": 429, "data": history_rows()}):
            request = AsyncMock(return_value=response)
            result = await RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW).resolve(
                member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR)
            self.assertFalse(result["found"]); self.assertEqual(request.await_count, 1)
        request = AsyncMock()
        result = await RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW).resolve(
            member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR,
            request_context={"identity_bridge_budget": {"roles": 0, "calls": 100}})
        self.assertFalse(result["found"]); request.assert_not_awaited()

    async def test_auth_and_cooldown_mark_shared_round_stopped(self):
        from src.infra.tuilan_ranking_evidence_client import RankingEvidenceError
        for response in ({"code": 403}, {"code": 0, "status_code": 429}, RankingEvidenceError("upstream_cooldown")):
            context = {}
            request = AsyncMock(side_effect=response) if isinstance(response, Exception) else AsyncMock(return_value=response)
            service = RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW)
            result = await service.resolve(member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR,
                                           request_context=context)
            self.assertFalse(result["found"])
            self.assertIs(context["personal_history_stopped"], True)
            await service.resolve(member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR,
                                  request_context=context)
            self.assertEqual(request.await_count, 1)

    async def test_newer_matches_do_not_change_original_anchor_prefix(self):
        future = [dict(history_rows()[0], match_id=100+i, start_time=ANCHOR+100-i,
                       server="新服", total_mmr=3000) for i in range(30)]
        request = AsyncMock(return_value={"code": 0, "data": future+history_rows()})
        result = await RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW).resolve(
            member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR)
        self.assertTrue(result["found"])
        self.assertEqual(result["kungfu_history_evidence"]["match_ids"], list(range(20, 10, -1)))

    async def test_prefix_keeps_losses_and_proves_window_end_for_fewer_than_ten(self):
        rows = history_rows()[:6]
        rows[1]["won"] = False
        rows.append(dict(rows[-1], match_id=1, start_time=SCOPE["season_start"]-1))
        request = AsyncMock(return_value={"code": 0, "data": rows})
        result = await RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW).resolve(
            member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR)
        self.assertTrue(result["found"])
        self.assertEqual(result["kungfu_history_evidence"]["sample_count"], 5)
        second = copy.deepcopy(rows); second[1]["total_mmr"] += 1
        request = AsyncMock(side_effect=[{"code": 0, "data": rows}, {"code": 0, "data": second}])
        result = await RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW).resolve(
            member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "personal_history_changed")

    async def test_weapon_change_invalidates_the_whole_two_observation_certificate(self):
        repo = FakeRepo()
        base = await repo.read_self_weapon(None, make_personal_member()["ranking_personal_history_evidence"]["latest_win"], None, None)
        changed = copy.deepcopy(base); changed["fingerprint"] = "c"*64
        repo.read_self_weapon = AsyncMock(side_effect=[base, changed])
        result = await RankingPersonalHistoryService(repo, AsyncMock(return_value={"code": 0, "data": history_rows()}),
            clock=lambda: NOW).resolve(member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "personal_history_changed")

    async def test_cancelled_caller_keeps_actual_owner_permit_and_starts_no_later_call(self):
        entered, finish = asyncio.Event(), asyncio.Event()
        async def blocked(endpoint, params):
            entered.set(); await finish.wait()
            return {"code": 0, "data": history_rows()}
        request = AsyncMock(side_effect=blocked)
        service = RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW)
        first = asyncio.create_task(service.resolve(member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR))
        await entered.wait(); first.cancel()
        with self.assertRaises(asyncio.CancelledError): await first
        second = asyncio.create_task(service.resolve(member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR))
        await asyncio.sleep(0); second.cancel()
        with self.assertRaises(asyncio.CancelledError): await second
        self.assertEqual(request.await_count, 1)
        finish.set()
        await asyncio.gather(*list(service._owners))
        self.assertEqual(request.await_count, 1)

    async def test_timeout_does_not_release_still_running_transport(self):
        entered, finish = asyncio.Event(), asyncio.Event()
        async def blocked(endpoint, params):
            entered.set(); await finish.wait()
            return {"code": 0, "data": history_rows()}
        request = AsyncMock(side_effect=blocked)
        service = RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW, deadline_seconds=1)
        result = await service.resolve(member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR)
        self.assertEqual(result["reason"], "personal_history_timeout")
        self.assertTrue(entered.is_set())
        self.assertTrue(service._owners)
        finish.set(); await asyncio.gather(*list(service._owners))
        self.assertEqual(request.await_count, 1)

    async def test_external_exception_text_never_becomes_public_reason(self):
        request = AsyncMock(side_effect=ValueError("fixture-secret-authentication-value"))
        result = await RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW).resolve(
            member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR)
        self.assertNotIn("fixture-secret", str(result))
        self.assertFalse(result["found"])

    async def test_late_auth_response_stops_round_even_after_caller_cancelled(self):
        entered, finish, context = asyncio.Event(), asyncio.Event(), {}
        async def blocked(endpoint, params):
            entered.set(); await finish.wait()
            return {"code": 403}
        service = RankingPersonalHistoryService(FakeRepo(), AsyncMock(side_effect=blocked), clock=lambda: NOW)
        task = asyncio.create_task(service.resolve(member(), ranking_personal_provenance(raw_row(), 48),
            SCOPE, ANCHOR, request_context=context))
        await entered.wait(); task.cancel()
        with self.assertRaises(asyncio.CancelledError): await task
        finish.set(); await asyncio.gather(*list(service._owners))
        self.assertIs(context["personal_history_stopped"], True)
        self.assertIs(context["auth"], True)

    async def test_timeout_late_auth_or_cooldown_stops_next_queued_role(self):
        from src.infra.tuilan_ranking_evidence_client import RankingEvidenceError
        for late in ({"code": 403}, {"code": 429}, RankingEvidenceError("upstream_cooldown")):
            with self.subTest(late=type(late).__name__ if isinstance(late, Exception) else late["code"]):
                entered, finish, context = asyncio.Event(), asyncio.Event(), {}
                async def blocked(endpoint, params):
                    entered.set(); await finish.wait()
                    if isinstance(late, Exception):
                        raise late
                    return late
                request = AsyncMock(side_effect=blocked)
                service = RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW,
                                                        deadline_seconds=1)
                first = await service.resolve(member(), ranking_personal_provenance(raw_row(), 48),
                    SCOPE, ANCHOR, request_context=context)
                self.assertEqual(first["reason"], "personal_history_timeout")
                self.assertTrue(entered.is_set())
                self.assertTrue(service._owners)
                second = asyncio.create_task(service.resolve(member(), ranking_personal_provenance(raw_row(), 48),
                    SCOPE, ANCHOR, request_context=context))
                await asyncio.sleep(0)
                self.assertEqual(request.await_count, 1)
                finish.set()
                result = await second
                if service._owners:
                    await asyncio.gather(*list(service._owners))
                self.assertIs(context.get("personal_history_stopped"), True)
                self.assertFalse(result["found"])
                self.assertEqual(request.await_count, 1)

    async def test_role_limit_and_explicit_numeric_identity_make_no_http_calls(self):
        for source, context in ((member(), {"personal_history_budget": {"roles": 20}}),
                                (dict(member(), global_id=GID), {})):
            request = AsyncMock()
            result = await RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW).resolve(
                source, ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR, request_context=context)
            self.assertFalse(result["found"]); request.assert_not_awaited()

    async def test_retry_after_400_is_shared_and_persists_into_next_round_at_301(self):
        now = [NOW]
        for field in ("retry_after", "retry_after_seconds"):
            with self.subTest(field=field):
                now[0] = NOW
                context = {}
                request = AsyncMock(return_value={"code": 429, field: 400})
                service = RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: now[0])
                await service.resolve(member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR,
                    request_context=context)
                self.assertEqual(context["personal_history_cooldown_until"], NOW+400)
                self.assertEqual(context["retry_after"], 400)
                now[0] = NOW+301
                next_context = {}
                await service.resolve(member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR,
                    request_context=next_context)
                self.assertEqual(request.await_count, 1)
                self.assertEqual(next_context["personal_history_cooldown_until"], NOW+400)

    async def test_invalid_retry_values_are_normalized_before_shared_publication(self):
        for value, delay in ((True, 300), (float("nan"), 300), (float("inf"), 300),
                             (-1, 300), (0, 300), (None, 300), ({}, 300), ("bad", 300), (999999, 3600)):
            with self.subTest(value=value):
                context = {}
                service = RankingPersonalHistoryService(FakeRepo(), AsyncMock(return_value={
                    "code": 429, "retry_after": value}), clock=lambda: NOW)
                await service.resolve(member(), ranking_personal_provenance(raw_row(), 48),
                    SCOPE, ANCHOR, request_context=context)
                self.assertEqual(context["retry_after"], delay)
                self.assertEqual(context["personal_history_cooldown_until"], NOW+delay)

    async def test_adapter_remaining_delay_is_preserved_and_waiting_round_cannot_bypass_own_cooldown(self):
        from src.infra.tuilan_ranking_evidence_client import RankingEvidenceError
        context = {}
        service = RankingPersonalHistoryService(FakeRepo(), AsyncMock(side_effect=
            RankingEvidenceError("upstream_cooldown", retry_after=99)), clock=lambda: NOW+301)
        await service.resolve(member(), ranking_personal_provenance(raw_row(), 48),
            SCOPE, ANCHOR, request_context=context)
        self.assertEqual(context["personal_history_cooldown_until"], NOW+400)
        entered, finish = asyncio.Event(), asyncio.Event()
        async def blocked(endpoint, params):
            entered.set(); await finish.wait()
            return {"code": 429, "retry_after": 400}
        request = AsyncMock(side_effect=blocked)
        service = RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW)
        first = asyncio.create_task(service.resolve(member(), ranking_personal_provenance(raw_row(), 48),
            SCOPE, ANCHOR, request_context={}))
        await entered.wait()
        second_context = {}
        second = asyncio.create_task(service.resolve(member(), ranking_personal_provenance(raw_row(), 48),
            SCOPE, ANCHOR, request_context=second_context))
        await asyncio.sleep(0); finish.set()
        await asyncio.gather(first, second)
        self.assertEqual(request.await_count, 1)
        self.assertEqual(second_context["personal_history_cooldown_until"], NOW+400)

    async def test_timeout_late_429_extends_both_service_and_adapter_cooldown(self):
        from src.infra.tuilan_ranking_evidence_client import TuilanRankingEvidenceClient, RankingEvidenceError
        from unittest.mock import patch
        now, mono = [NOW], [0.0]
        entered, finish, context = asyncio.Event(), asyncio.Event(), {}
        async def blocked(*args, **kwargs):
            entered.set(); await finish.wait()
            return {"code": 429, "retry_after_seconds": 400}
        http = SimpleNamespace(arequest_json=AsyncMock(side_effect=blocked))
        adapter = TuilanRankingEvidenceClient(http, interval=0, clock=lambda: mono[0], timeout=3)
        service = RankingPersonalHistoryService(FakeRepo(), adapter.request, clock=lambda: now[0], deadline_seconds=1)
        with patch("src.infra.tuilan_ranking_evidence_client.build_tuilan_request", return_value=({}, "{}")):
            result = await service.resolve(member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR,
                request_context=context)
            self.assertEqual(result["reason"], "personal_history_timeout")
            self.assertTrue(entered.is_set()); self.assertTrue(service._owners)
            finish.set(); await asyncio.gather(*list(service._owners))
            self.assertEqual(context["personal_history_cooldown_until"], NOW+400)
            self.assertEqual(adapter.cooldown_until, 400)
            now[0], mono[0] = NOW+301, 301
            await service.resolve(member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR,
                request_context={})
            with self.assertRaises(RankingEvidenceError):
                await adapter.request("replay", {"match_id": 1})
            self.assertEqual(http.arequest_json.await_count, 1)

    async def test_original_server_is_checked_at_anchor_not_current_ranking_server(self):
        raw = raw_row(); raw["personInfo"]["server"] = "新服"
        request = AsyncMock(return_value={"code": 0, "data": history_rows()})
        result = await RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW).resolve(
            member(), ranking_personal_provenance(raw, 48), SCOPE, ANCHOR)
        self.assertTrue(result["found"]); self.assertEqual(result["server"], "旧服")
        rows = history_rows(); rows[0]["total_mmr"] += 1
        request = AsyncMock(return_value={"code": 0, "data": rows})
        result = await RankingPersonalHistoryService(FakeRepo(), request, clock=lambda: NOW).resolve(
            member(), ranking_personal_provenance(raw, 48), SCOPE, ANCHOR)
        self.assertFalse(result["found"])


def weapon_database():
    row = document(20, 19000)
    target = row["data"]["detail"]["team1"]["players_info"][0]
    snapshot = build_equipment_snapshot([{"pos": 0, "ui_id": "weapon", "name": "测试紫武",
        "quality": 4, "icon": "https://example.invalid/weapon.png"}])
    target.update(person_id=ACCOUNT, mmr=2500, equipment_snapshot_hash=snapshot["snapshot_hash"])
    return SimpleNamespace(jjc_match_detail=Collection([row]), jjc_equipment_snapshot=Collection([snapshot]))


class RepoTests(unittest.IsolatedAsyncioTestCase):
    async def test_root_season_conflict_keeps_kungfu_but_never_publishes_weapon(self):
        for nested_season in (None, SCOPE["season_id"]):
            with self.subTest(nested_season=nested_season):
                db = weapon_database()
                row = db.jjc_match_detail.rows[0]
                row["season_id"] = "different-season"
                if nested_season is not None:
                    row["data"]["season_id"] = nested_season
                    row["data"]["detail"]["season_id"] = nested_season
                service = RankingPersonalHistoryService(JjcRankingPersonalHistoryRepo(db=db),
                    AsyncMock(return_value={"code": 0, "data": history_rows()}), clock=lambda: NOW)
                result = await service.resolve(member(), ranking_personal_provenance(raw_row(), 48), SCOPE, ANCHOR)
                self.assertTrue(result["found"])
                self.assertEqual("灵素", result["kungfu"])
                self.assertEqual("unknown", result["local_win_packet"]["equipment_state"])
                self.assertEqual("personal_weapon_season_conflict",
                    result["local_win_packet"]["missing_reasons"]["weapon"])
                self.assertEqual([], db.jjc_equipment_snapshot.calls)

    async def test_unique_account_history_tuple_reads_only_target_snapshot(self):
        db = weapon_database()
        latest = {"match_id": 20, "match_time": 19000, "kungfu_id": 10626,
                  "server": "旧服", "zone": "电信区", "total_mmr": 2500, "won": True}
        result = await JjcRankingPersonalHistoryRepo(db=db).read_self_weapon(
            ranking_personal_provenance(raw_row(), 48), latest, SCOPE, ANCHOR)
        self.assertEqual(result["packet"]["equipment_state"], "purple")
        self.assertEqual(result["packet"]["teammates"], [])
        self.assertIs(result["packet"]["team_ready"], False)
        self.assertEqual(len(db.jjc_equipment_snapshot.calls), 1)

    async def test_ambiguous_account_or_missing_latest_target_never_uses_older_match(self):
        for ambiguous in (False, True):
            db = weapon_database()
            players = db.jjc_match_detail.rows[0]["data"]["detail"]["team1"]["players_info"]
            if ambiguous:
                players[1] = copy.deepcopy(players[0]); players[1]["role_name"] = "其他角色·旧服"
            else:
                players[0]["mmr"] = 2499
            latest = {"match_id": 20, "match_time": 19000, "kungfu_id": 10626,
                      "server": "旧服", "zone": "电信区", "total_mmr": 2500, "won": True}
            result = await JjcRankingPersonalHistoryRepo(db=db).read_self_weapon(
                ranking_personal_provenance(raw_row(), 48), latest, SCOPE, ANCHOR)
            self.assertEqual(result["packet"]["equipment_state"], "unknown")
            self.assertEqual(len(db.jjc_equipment_snapshot.calls), 0)

    async def test_snapshot_body_and_explicit_replay_conflicts_are_not_weapon_evidence(self):
        for kind in ("snapshot", "replay_kungfu", "match_id", "type", "time", "zone", "won"):
            db = weapon_database()
            detail = db.jjc_match_detail.rows[0]["data"]["detail"]
            replay = db.jjc_match_detail.rows[0]["data"]["replay"]["data"]
            if kind == "snapshot": db.jjc_equipment_snapshot.rows[0]["armors"][0]["name"] = "tampered"
            elif kind == "replay_kungfu": replay["players"][0]["kungfu_id"] = 10003
            elif kind == "match_id": replay["match_id"] = 0
            elif kind == "type": detail["basic_info"]["type"] = True
            elif kind == "time": detail["match_time"] += 1
            elif kind == "zone": replay["players"][0]["zone"] = "双线区"
            elif kind == "won": detail["team1"]["won"] = "true"
            latest = make_personal_member()["ranking_personal_history_evidence"]["latest_win"]
            result = await JjcRankingPersonalHistoryRepo(db=db).read_self_weapon(
                ranking_personal_provenance(raw_row(), 48), latest, SCOPE, ANCHOR)
            with self.subTest(kind=kind): self.assertEqual(result["packet"]["equipment_state"], "unknown")

    async def test_only_detail_mmr_maps_to_history_total_mmr(self):
        db = weapon_database()
        target = db.jjc_match_detail.rows[0]["data"]["detail"]["team1"]["players_info"][0]
        target.update(mmr=2499, score=2500, total_score=2500)
        latest = make_personal_member()["ranking_personal_history_evidence"]["latest_win"]
        result = await JjcRankingPersonalHistoryRepo(db=db).read_self_weapon(
            ranking_personal_provenance(raw_row(), 48), latest, SCOPE, ANCHOR)
        self.assertEqual(result["packet"]["equipment_state"], "unknown")


if __name__ == "__main__": unittest.main()
