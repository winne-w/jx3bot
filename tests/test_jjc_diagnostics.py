import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx

from src.services.jx3 import jjc_account_runtime as rt
from src.services.jx3.jjc_match_data_sync import JjcMatchDataSyncService
from tests.test_jjc_match_data_sync import FakeRepo, FakeHistoryClient, _noop_sleep


class Diagnostics(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.doc = {"independent": True, "accounts": [{"id": "02", "enabled": True}],
                    "profiles": {"02": 1}, "verified": {"02": 1}, "sealed": {"02": 1}}
        self.db = MagicMock()
        self.db.jjc_sync_state.find_one.return_value = None
        self.wid = rt.slots("02")[1]
        for name, value in (("open_profile", {}), ("load_roster", self.doc),
                            ("build_tuilan_request", ({}, "{}"))):
            p = patch.object(rt, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def test_logging_and_scope(self):
        for response, kind, http, scope in [
            (httpx.ReadTimeout("PRIVATE"), "ReadTimeout", "-", "network_error"),
            (httpx.ConnectError("PRIVATE"), "ConnectError", "-", "network_error"),
            (httpx.ProxyError("PRIVATE"), "ProxyError", "-", "network_error"),
            (httpx.Response(200, content=b"PRIVATE"), "InvalidJSON", 200, "network_error"),
            (httpx.Response(200, json=[]), "UnexpectedJSON", 200, "network_error"),
            (httpx.Response(200, json={}), "EmptyObject", 200, "network_error"),
            (httpx.Response(503, json={"msg": "PRIVATE"}), "HTTPStatus", 503, "network_error"),
            (httpx.Response(401, json={"code": -700}), "HTTPStatus", 401, "auth_required"),
            (httpx.Response(403, content=b"PRIVATE"), "HTTPStatus", 403, "forbidden"),
            (httpx.Response(429, json={}), "HTTPStatus", 429, "rate_limited"),
            (httpx.Response(200, json={"msg": "ticket expired"}), "Business", 200, "expired"),
        ]:
            with self.subTest(kind=kind, http=http), patch.object(rt.httpx, "Client") as client, \
                    patch.object(rt, "network_failure") as local, patch.object(rt, "record_failure") as record, \
                    patch.object(rt, "logger") as log:
                client.return_value.__enter__.return_value.post.side_effect = [response]
                session = rt.Session(self.db, self.doc, "02", self.wid)
                result = session(rt.HISTORY + "?PRIVATE", {"PRIVATE": 1})
                self.assertEqual(session.stop, scope)
                self.assertNotIn("code", result)
                self.assertNotIn("401", str(result))
                session(rt.HISTORY, {})
                log.warning.assert_called_once()
                line = log.warning.call_args.args[0]
                for part in (kind, f"http={http}", "account=02", self.wid, "match/history", "elapsed_ms="):
                    self.assertIn(part, line)
                self.assertNotIn("PRIVATE", line)
                self.assertEqual(local.called, scope == "network_error")
                self.assertEqual(record.called, not local.called)

    def test_probe_and_success(self):
        self.db.jjc_sync_identity_queue.find_one.return_value = {"global_role_id": "PRIVATE"}
        with patch.object(rt.httpx, "Client") as client, patch.object(rt, "logger") as log:
            client.return_value.__enter__.return_value.post.side_effect = [
                httpx.Response(502, json={"code": 3, "msg": "PRIVATE"}),
                httpx.Response(200, json={"code": 0, "data": [{"match_id": 1}]}),
            ]
            info = {}
            self.assertEqual(rt.probe(self.db, {}, info, "02"), "network_error")
            self.assertEqual((info["http"], info["worker"], info["code"]), (502, "probe", 3))
            self.assertNotIn("PRIVATE", str(info))
            self.assertEqual(rt.probe(self.db, {}, {}, "02"), "online")
            log.warning.assert_called_once()

    async def test_wrapped_failure_releases_both_leases(self):
        await self.check_release(False)

    async def test_raised_failure_releases_both_leases(self):
        await self.check_release(True)

    async def check_release(self, raises):
        repo = FakeRepo()
        repo.claimed_queued_role = dict(status="queued", identity_key="global:seed", server="test",
                                        name="seed", global_role_id="seed")
        session = rt.Session(self.db, self.doc, "02", self.wid)

        async def detail(**kwargs):
            session.stop = "network_error"
            if raises:
                raise ValueError("adapter rejected response")
            return {"error": True, "message": "unknown_error"}

        service = JjcMatchDataSyncService(repo=repo, current_season="test", current_season_start="2026-04-24",
            match_history_client=FakeHistoryClient([{"data": [{"match_id": 22, "match_time": 1810000000,
                                                              "pvpType": 3}]}]),
            inspect_service=SimpleNamespace(get_match_detail=detail), sleep_func=_noop_sleep)
        token = rt.account_request.set(session)
        try:
            result = await service.worker_tick(mode="full", worker_id=self.wid)
        finally:
            rt.account_request.reset(token)
        self.assertFalse(result["processed"])
        self.assertFalse(repo.paused)
        self.assertIsNone(repo.failure_release)
        self.assertEqual(repo.interrupted_release["identity_key"], "global:seed")
        self.assertEqual(repo.released_match_details[0]["match_id"], 22)
        reason = repo.released_match_details[0]["reason"]
        self.assertIn("network_error", reason)
        self.assertNotIn("鉴权", reason)
        self.assertNotIn("401", reason)
