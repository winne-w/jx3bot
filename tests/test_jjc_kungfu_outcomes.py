"""Direct-query failure kinds remain explicit before local-history fallback."""
import asyncio
import copy
import unittest
from unittest.mock import AsyncMock, Mock, patch

from src.infra.tuilan_kungfu_client import KungfuQueryError, TuilanKungfuClient
from src.services.jx3.jjc_kungfu_policy import KungfuPolicy, make_scope
from src.storage.mongo_repos.jjc_kungfu_refresh_repo import QueueIntegrityError
from tests import test_jjc_kungfu_refresh as refresh_fixtures


class DirectOutcomeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        refresh_fixtures.RefreshServiceTests.setUp(self)
        self.queue.register = AsyncMock()
        self.queue.claim_identity = AsyncMock(return_value=copy.deepcopy(self.task))

    async def publish(self, *args):
        return await refresh_fixtures.RefreshServiceTests.publish(self, *args)

    async def test_outcome_success_and_optional_wrapper_keep_persisted_contract(self):
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual(outcome["status"], "success")
        self.assertIsNone(outcome["reason"])
        self.assertEqual(outcome["result"], self.identity["jjc_kungfu"])
        self.assertEqual(outcome["generation"], 7)
        self.assertEqual(outcome["scope"], self.policy.scope)

    async def test_outcome_upstream_error_is_not_identity_or_integrity_error(self):
        self.client.query.side_effect = KungfuQueryError("authentication_failed", auth=True)
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual((outcome["status"], outcome["reason"]),
                         ("upstream_failure", "authentication_failed"))
        self.assertTrue(outcome["auth"])
        self.assertIsNone(outcome["result"])
        self.assertEqual((await self.service.query_now_outcome(self.identity))["status"], "cooldown")

    async def test_outcome_typed_identity_mismatch_cannot_allow_local_fallback(self):
        self.client.query.side_effect = KungfuQueryError("identity_mismatch")
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual((outcome["status"], outcome["reason"]),
                         ("identity_changed", "identity_mismatch"))

    async def test_query_token_mismatch_remains_nonpublishing_identity_failure(self):
        self.client.query.side_effect = KungfuQueryError("query_token_mismatch")
        before = copy.deepcopy(self.identity)
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual((outcome["status"], outcome["reason"]),
                         ("identity_changed", "query_token_mismatch"))
        self.assertIsNone(outcome["result"])
        self.assertEqual(outcome["locator_before"], outcome["locator_after"])
        self.assertEqual(self.identity, before)
        self.roles.publish_jjc_kungfu_if_newer.assert_not_awaited()
        self.queue.complete.assert_awaited_once()

    async def test_query_token_mismatch_does_not_hide_scope_or_identity_change(self):
        for change in ("scope", "name", "global_role_id"):
            with self.subTest(change=change):
                self.setUp()
                current = [self.policy]
                self.service.policy = lambda: current[0]
                async def changed(*args):
                    if change == "scope":
                        current[0] = KungfuPolicy(make_scope("different-season", 200))
                    else:
                        self.identity[change] = "changed-value"
                    raise KungfuQueryError("query_token_mismatch")
                self.client.query.side_effect = changed
                outcome = await self.service.query_now_outcome(copy.deepcopy(self.identity))
                self.assertEqual(outcome["status"], "scope_changed" if change == "scope" else "identity_changed")
                self.assertNotEqual(outcome["reason"], "query_token_mismatch")
                self.roles.publish_jjc_kungfu_if_newer.assert_not_awaited()

    async def test_query_token_mismatch_does_not_hide_expired_or_rejected_ack_lease(self):
        for expired in (False, True):
            with self.subTest(expired=expired):
                self.setUp()
                async def failed(*args):
                    if expired:
                        self.now = self.task["lease_expires_at"] + 1
                    raise KungfuQueryError("query_token_mismatch")
                self.client.query.side_effect = failed
                self.queue.complete.return_value = False
                outcome = await self.service.query_now_outcome(self.identity)
                self.assertEqual(outcome["status"], "lease_lost")
                self.assertNotEqual(outcome["reason"], "query_token_mismatch")
                self.roles.publish_jjc_kungfu_if_newer.assert_not_awaited()

    async def test_query_token_mismatch_does_not_hide_failure_ack_uncertainty(self):
        self.client.query.side_effect = KungfuQueryError("query_token_mismatch")
        self.queue.complete.side_effect = OSError("ack unavailable")
        self.queue.get_by_id.return_value = None
        self.queue.get_by_id.side_effect = None
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual(outcome["status"], "integrity_failure")
        self.assertNotEqual(outcome["reason"], "query_token_mismatch")
        self.roles.publish_jjc_kungfu_if_newer.assert_not_awaited()

    async def test_query_token_mismatch_post_read_failure_cannot_open_local_fallback(self):
        async def failed(*args):
            self.roles.get_by_id.side_effect = OSError("identity read unavailable")
            raise KungfuQueryError("query_token_mismatch")
        self.client.query.side_effect = failed
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual(outcome["status"], "integrity_failure")
        self.assertNotEqual(outcome["reason"], "query_token_mismatch")
        self.roles.publish_jjc_kungfu_if_newer.assert_not_awaited()

    async def test_outcome_explicit_upstream_scope_mismatch_is_not_plain_failure(self):
        self.client.query.side_effect = KungfuQueryError("scope_mismatch")
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual((outcome["status"], outcome["reason"]), ("scope_changed", "scope_mismatch"))

    def display_client(self, history):
        client = TuilanKungfuClient(clock=lambda: self.now, display_enabled=True,
                                   request_delay=(0, 0), http_client=Mock())
        client._request = AsyncMock(side_effect=[{"code": 0, "data": {"role_info": {
            "role_id": self.identity["game_role_id"], "zone": self.identity["zone"],
            "server": self.identity["server"], "name": self.identity["name"],
            "global_role_id": self.identity["global_role_id"]}}}, history])
        self.service.client = client
        return client

    async def test_display_history_auth_or_rate_failure_remains_control_signal_without_kungfu(self):
        for response, auth, limited in (({"code": 403, "message": "token expired"}, True, False),
                                        ({"code": 429, "retry_after": 400}, False, True)):
            with self.subTest(response=response):
                self.service.cooldown_until = 0
                client = self.display_client(response)
                with patch("src.infra.tuilan_kungfu_client.maybe_notify_tuilan_auth_error"):
                    result = await self.service.query_now_outcome(self.identity)
                self.assertEqual(result["status"], "no_kungfu")
                self.assertEqual((result["auth"], result["rate_limited"]), (auth, limited))
                self.assertGreaterEqual(self.service.cooldown_until, self.now + 300)
                self.assertEqual(client._request.await_count, 2)
                self.assertEqual((await self.service.query_now_outcome(self.identity))["status"], "cooldown")
                self.assertEqual(client._request.await_count, 2)
                self.roles.publish_jjc_kungfu_if_newer.assert_not_awaited()

    async def test_display_history_scope_mismatch_never_becomes_no_kungfu(self):
        client = self.display_client({"code": 0, "season_id": "wrong-season", "data": []})
        result = await self.service.query_now_outcome(self.identity)
        self.assertEqual((result["status"], result["reason"]), ("scope_changed", "scope_mismatch"))
        self.assertEqual(client._request.await_count, 2)
        self.roles.publish_jjc_kungfu_if_newer.assert_not_awaited()

    async def test_outcome_identity_move_during_failed_request_cannot_use_old_locator(self):
        async def changed(*args):
            self.identity["server"] = "new-server"
            raise KungfuQueryError("request_timeout")

        self.client.query.side_effect = changed
        outcome = await self.service.query_now_outcome(dict(self.identity))
        self.assertEqual(outcome["status"], "identity_changed")
        self.assertNotEqual(outcome["locator_before"], outcome["locator_after"])

    async def test_outcome_failure_with_lost_ack_lease_is_not_plain_upstream(self):
        self.client.query.side_effect = KungfuQueryError("request_timeout")
        self.queue.complete.return_value = False
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual((outcome["status"], outcome["reason"]),
                         ("lease_lost", "completion_lease_lost"))

    async def test_outcome_reservation_and_integrity_failures_are_separate(self):
        self.queue.register.side_effect = OSError("reservation unavailable")
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual(outcome["status"], "reservation_failed")
        self.client.query.assert_not_awaited()
        self.queue.register.side_effect = QueueIntegrityError("counter invalid")
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual(outcome["status"], "integrity_failure")
        with self.assertRaises(QueueIntegrityError):
            await self.service.query_now_outcome(self.identity, raise_integrity_errors=True)

    async def test_outcome_changed_identity_is_detected_before_upstream(self):
        stale = dict(self.identity, name="previous-name")
        outcome = await self.service.query_now_outcome(stale)
        self.assertEqual((outcome["status"], outcome["reason"]),
                         ("identity_changed", "identity_changed"))
        self.client.query.assert_not_awaited()

    async def test_outcome_boolean_integer_locator_change_is_not_equal(self):
        self.identity["global_id"] = 1
        stale = copy.deepcopy(self.identity)
        self.identity["global_id"] = True
        outcome = await self.service.query_now_outcome(stale)
        self.assertEqual(outcome["status"], "identity_changed")
        self.client.query.assert_not_awaited()

    async def test_outcome_scope_and_lost_lease_are_not_upstream_failures(self):
        current = [self.policy]
        self.service.policy = lambda: current[0]

        async def change_scope(*args):
            current[0] = KungfuPolicy(make_scope("different-season", 200))
            return self.client.query.return_value

        self.client.query.side_effect = change_scope
        self.assertEqual((await self.service.query_now_outcome(self.identity))["status"], "scope_changed")
        current[0] = self.policy
        self.client.query.side_effect = None
        self.queue.get_by_id.side_effect = None
        self.queue.get_by_id.return_value = None
        self.assertEqual((await self.service.query_now_outcome(self.identity))["status"], "lease_lost")

    async def test_outcome_no_legal_kungfu_is_explicit(self):
        self.client.query.return_value["indicator_data"] = {}
        self.client.query.return_value["matches"] = []
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertIn(outcome["status"], ("no_kungfu", "upstream_failure"))
        self.assertIsNone(outcome["result"])

    async def test_outcome_reuses_only_successful_exact_indicator_request(self):
        info = {"role_id": self.identity["game_role_id"], "zone": self.identity["zone"],
                "server": self.identity["server"], "name": self.identity["name"],
                "global_role_id": self.identity["global_role_id"]}
        self.client.query.return_value["indicator_data"] = {"role_info": info}
        self.client.query.return_value["matches"] = []
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual(outcome["status"], "no_kungfu")
        reused = outcome["request_context"]["indicator"]
        self.assertEqual(reused["params"], {key: info[key] for key in ("role_id", "zone", "server")})
        self.assertEqual(reused["response"], {"code": 0, "data": {"role_info": info}})

    async def test_outcome_missing_or_contradictory_indicator_fields_are_not_reusable(self):
        base = {"role_id": self.identity["game_role_id"], "zone": self.identity["zone"],
                "server": self.identity["server"], "name": self.identity["name"],
                "global_role_id": self.identity["global_role_id"]}
        for field in ("role_id", "zone", "server", "name", "global_role_id"):
            for missing in (False, True):
                info = {**base, field: "different"}
                if missing:
                    info.pop(field)
                self.client.query.return_value["indicator_data"] = {"role_info": info}
                self.client.query.return_value["matches"] = []
                outcome = await self.service.query_now_outcome(self.identity)
                with self.subTest(field=field, missing=missing):
                    self.assertNotIn("indicator", outcome["request_context"])
        self.client.query.side_effect = KungfuQueryError("request_timeout")
        self.assertIsNone((await self.service.query_now_outcome(self.identity))["request_context"])

    async def test_outcome_unknown_publication_is_never_local_success(self):
        self.roles.publish_jjc_kungfu_if_newer.side_effect = OSError("write response missing")
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual((outcome["status"], outcome["reason"]),
                         ("persistence_uncertain", "publication_unconfirmed"))
        self.assertIsNone(outcome["result"])

    async def test_outcome_unknown_write_confirmed_by_exact_readback_is_success(self):
        async def uncertain(*args):
            await self.publish(*args)
            raise OSError("write acknowledgement missing")

        self.roles.publish_jjc_kungfu_if_newer.side_effect = uncertain
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual(outcome["status"], "success")
        self.assertEqual(outcome["result"]["publish_version"], 7)

    async def test_outcome_publication_integrity_error_is_never_relabelled_success(self):
        self.roles.publish_jjc_kungfu_if_newer.side_effect = QueueIntegrityError("invalid publication")
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual((outcome["status"], outcome["reason"]),
                         ("integrity_failure", "queue_integrity_error"))
        self.assertIsNone(outcome["result"])

    async def test_outcome_saved_generation_with_changed_locator_does_not_confirm_success(self):
        async def uncertain(*args):
            await self.publish(*args)
            self.identity["name"] = "new-name"
            raise OSError("write acknowledgement missing")

        self.roles.publish_jjc_kungfu_if_newer.side_effect = uncertain
        outcome = await self.service.query_now_outcome(dict(self.identity))
        self.assertEqual(outcome["status"], "identity_changed")
        self.assertIsNone(outcome["result"])

    async def test_outcome_readback_after_ack_failure_preserves_real_success(self):
        self.queue.complete.side_effect = OSError("acknowledgement missing")
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual(outcome["status"], "success")
        self.assertEqual(outcome["result"], self.identity["jjc_kungfu"])
        self.queue.complete.assert_awaited_once()

    async def test_outcome_uncertain_readback_failure_stays_uncertain(self):
        self.roles.publish_jjc_kungfu_if_newer.side_effect = OSError("write acknowledgement missing")
        self.roles.get_by_id.side_effect = [copy.deepcopy(self.identity), OSError("read missing"),
                                          OSError("read missing")]
        outcome = await self.service.query_now_outcome(self.identity)
        self.assertEqual(outcome["status"], "persistence_uncertain")
        self.assertIsNone(outcome["result"])

    async def test_outcome_cancellation_propagates_without_ack(self):
        self.client.query.side_effect = asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            await self.service.query_now_outcome(self.identity)
        self.queue.complete.assert_not_awaited()
