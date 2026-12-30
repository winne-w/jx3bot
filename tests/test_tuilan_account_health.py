import unittest
from unittest.mock import MagicMock

from src.services.jx3.tuilan_account_service import classify, snapshot, report


class AccountTests(unittest.TestCase):
    def test_legacy_is_not_verified_online(self):
        view = snapshot({"paused": True, "reason": "403"}, [], 4, 100, legacy=True)
        self.assertEqual([a["status"] for a in view["accounts"]], ["legacy", "unconfigured"])
        self.assertEqual(view["global"], "forbidden")

    def test_denied_is_not_expiry(self):
        self.assertEqual(classify("推栏鉴权失败 403"), "forbidden")
        self.assertEqual(classify("403 ticket expired"), "forbidden")
        self.assertEqual(classify("429"), "rate_limited")
        self.assertEqual(classify("ticket expired"), "expired")
        self.assertEqual(classify("ConnectTimeout"), "network_error")
        self.assertEqual(classify("管理员暂停"), "paused")

    def test_snapshot(self):
        view = snapshot({"paused": True, "reason": "403 sensitive"}, [], 4, 100)
        self.assertEqual(view["global"], "forbidden")
        self.assertEqual(len(view["accounts"]), 2)
        self.assertEqual(view["accounts"][0]["status"], "unconfigured")
        self.assertNotIn("sensitive", str(view))
        self.assertEqual(view["workers"], 4)

    def test_whitelist(self):
        docs = [{"_id": "01", "enabled": True, "status": "online",
                 "version": 1, "secret": "sensitive", "heartbeat": 1},
                {"_id": "02", "enabled": False, "status": "online"},
                {"_id": "04", "status": "sensitive"}]
        view = snapshot({}, docs, 0, 500)
        self.assertNotIn("sensitive", str(view))
        self.assertEqual(view["accounts"][0]["status"], "stale")
        self.assertEqual(view["accounts"][1]["status"], "disabled")

    def test_version(self):
        col = MagicMock()
        col.update_one.return_value.matched_count = 0
        self.assertFalse(report(col, "01", 1, "expired", 100))
        query = col.update_one.call_args.args[0]
        self.assertEqual(query["version"], 1)
        self.assertTrue(query["enabled"])
        with self.assertRaises(ValueError):
            report(col, "04", 1, "online", 100)
