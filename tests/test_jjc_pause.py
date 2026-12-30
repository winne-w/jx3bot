import asyncio
import time
from unittest.mock import AsyncMock, patch

from src.services.jx3 import jjc_account_runtime as rt
from src.services.jx3.jjc_pause import blocked
from src.services.jx3.jjc_private_admin import execute
from tests.test_jjc_roster_mongo import MongoTests as Base


class Isolation(Base):
    def exercise(self, db):
        ids = ("01", "02")
        col = db.tuilan_rosters
        col.insert_one({"_id": "main", "revision": 1, "independent": True, "external": True,
                        "accounts": [{"id": k, "enabled": True} for k in ids],
                        **{field: dict.fromkeys(ids, 1) for field in ("profiles", "verified", "sealed")}})
        db.jjc_sync_state.insert_one({"key": "global", "paused": False})
        wid = rt.slots("02")[2]

        def available():
            doc = col.find_one()
            return [w for k in rt.eligible(doc) for w in rt.slots(k) if not blocked(doc, w)]

        def call(data):
            with patch.object(rt, "open_profile", return_value={}), patch.object(rt, "request", return_value=data):
                return rt.Session(db, col.find_one(), "02", wid)(rt.HISTORY, {})

        self.assertEqual(len(available()), 8)
        for invalid in ("01 4", "02 -1", "02 0 extra", "01.$ 1"):
            execute(db, "Worker暂停", invalid)
        self.assertEqual(len(available()), 8)
        with patch.object(rt, "open_profile", return_value={}):
            running = rt.Session(db, col.find_one(), "02", wid)
        self.assertIn("暂停", execute(db, "Worker暂停", "02 2"))
        with patch.object(rt, "request") as upstream:
            running(rt.HISTORY, {})
            upstream.assert_not_called()
        self.assertNotIn(wid, available())
        self.assertEqual(len(available()), 7)
        with patch.object(rt, "database", return_value=db):
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(rt.dispatch(AsyncMock(), mode="full", worker_id=wid))
        execute(db, "暂停", "02")
        self.assertEqual(available(), rt.slots("01"))
        self.assertIn("账号暂停", execute(db, "Worker恢复", "02 2"))
        self.assertEqual(available(), rt.slots("01"))
        execute(db, "恢复", "02")
        self.assertEqual(len(available()), 8)
        call({"error": "network_error"})
        col.update_one({}, {"$set": {"holds.02_2.until": 1}})
        call({"code": 0, "data": []})
        self.assertNotIn("02_2", col.find_one()["holds"])
        for delay in (10, 30, None):
            call({"status_code": 502, "error": "secret"})
            doc = col.find_one()
            self.assertNotIn("secret", str(doc))
            self.assertEqual(len(available()), 7)
            hold = doc["holds"]["02_2"]
            if delay:
                self.assertAlmostEqual(hold["until"] - time.time(), delay, delta=2)
                col.update_one({}, {"$set": {"holds.02_2.until": 1}})
            else:
                self.assertNotIn("until", hold)
        with patch.object(rt, "send_alert", new=AsyncMock(return_value=True)) as send:
            asyncio.run(rt.notify(db, col.find_one()))
            asyncio.run(rt.notify(db, col.find_one()))
            send.assert_awaited_once()
            self.assertIn("Worker恢复 02 2", str(send.await_args))
        self.assertIn("502", execute(db, "Worker状态", ""))
        execute(db, "Worker恢复", "02 2")
        call({"status_code": 401, "code": -700})
        self.assertFalse(db.jjc_sync_state.find_one()["paused"])
        self.assertEqual(available(), rt.slots("01"))
        self.assertNotIn("02", col.find_one()["verified"])
        self.assertNotIn("02", col.find_one().get("resume", {}))
        self.assertEqual(rt.failure({"status_code": 403, "code": -700}), "forbidden")
        stale = col.find_one()
        stale["profiles"]["01"] = 9
        rt.record_failure(db, stale, "01", "forbidden")
        self.assertFalse(db.jjc_sync_state.find_one()["paused"])
        rt.record_failure(db, col.find_one(), "01", "forbidden")
        self.assertTrue(db.jjc_sync_state.find_one()["paused"])
        execute(db, "Worker暂停", "01 0")
        self.assertIn("全局暂停", execute(db, "Worker恢复", "01 0"))
        self.assertTrue(db.jjc_sync_state.find_one()["paused"])


del Base
