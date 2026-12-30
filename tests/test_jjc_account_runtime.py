import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock
from src.infra import jjc_profile_vault as vault
from src.services.jx3 import jjc_account_runtime as rt
from src.services.jx3.jjc_private_admin import execute, save_message
from tests.test_jjc_roster_mongo import MongoTests as _MongoTests
from tests.test_jjc_private_profile import FORM


class Guards(unittest.TestCase):
    def test_probe(self):
        self.assertTrue(rt.accepted({"code": 0, "data": [{"match_id": 123}]}))
        for data in (None, {}, {"code": 0, "data": []}, {"code": 403, "data": [{"match_id": 1}]}):
            self.assertFalse(rt.accepted(data))
        self.assertEqual(rt.failure({"code": 403, "msg": "ticket expired"}), "forbidden")
        self.assertEqual(rt.failure({"code": 429}), "rate_limited")
        self.assertEqual(rt.failure({"status_code": 401}), "manual_required")
        self.assertEqual(rt.failure({"msg": "ticket expired"}), "expired")


class Runtime(_MongoTests):
    def exercise(self, db):
        col = db.tuilan_rosters
        col.insert_one({"_id": "main", "revision": 1, "accounts": [
            {"id": "01", "enabled": True}, {"id": "02", "enabled": False}]})
        db.jjc_sync_state.insert_one({"key": "global", "paused": False})
        with tempfile.TemporaryDirectory() as tmp, patch.object(vault, "ROOT", Path(tmp)/"p"), \
                patch.object(rt, "initial_profile", return_value={"ticket": "test01"}), \
                patch.object(rt, "probe", return_value="online") as probe:
            save_message(db, FORM)
            before = col.find_one()["sealed"]["02"]
            self.assertEqual(rt.migrate(db), "online")
            self.assertEqual(col.find_one()["sealed"]["02"], before)
            self.assertIn("已验证", execute(db, "检查", "02", True))
            self.assertIn("已启用", execute(db, "启用", "02", True))
            original = col.find_one()
            self.assertEqual(rt.eligible(original), ["01", "02"])
            self.assertEqual(rt.migrate(db), "already")
            asyncio.run(self.concurrent(db))
            col.update_one({}, {"$set": {"external": True}})
            asyncio.run(self.external(db))
            col.update_one({}, {"$unset": {"external": ""}})
            rt.record_failure(db, original, "02", "expired")
            self.assertEqual(rt.eligible(col.find_one()), ["01"])
            self.assertFalse(db.jjc_sync_state.find_one()["paused"])
            with patch.object(rt, "send_alert", new=AsyncMock(return_value=False)) as send:
                asyncio.run(rt.notify(db, col.find_one()))
                asyncio.run(rt.notify(db, col.find_one()))
                send.assert_awaited_once()
                self.assertNotIn("fake", str(send.await_args))
                self.assertIn("发送失败", execute(db, "查看", "02"))
            self.assertIn("恢复", save_message(db, "02\nticket=updated"))
            self.assertEqual(rt.eligible(col.find_one()), ["01", "02"])
            rt.record_failure(db, original, "02", "expired")
            self.assertEqual(rt.eligible(col.find_one()), ["01", "02"])
            rt.record_failure(db, col.find_one(), "02", "expired")
            self.assertIn("取消", execute(db, "禁用", "02"))
            save_message(db, "02\nticket=new")
            self.assertEqual(rt.eligible(col.find_one()), ["01"])
            probe.return_value = "network_error"
            self.assertIn("网络", execute(db, "检查", "02"))
            self.assertIn("未验证", execute(db, "启用", "02"))
            rt.record_failure(db, col.find_one(), "01", "rate_limited")
            self.assertTrue(db.jjc_sync_state.find_one()["paused"])

    async def external(self, db):
        from src.utils.tuilan_request import account_request
        seen = []

        async def tick(**kwargs):
            seen.append(account_request.get().key)
            return {"idle": True}

        with patch.object(rt, "database", return_value=db):
            for key in ("02", "01"):
                await asyncio.gather(*(rt.dispatch(tick, mode="full", worker_id=w)
                                       for w in rt.slots(key)))
            await rt.dispatch(tick, mode="full", worker_id="bot:legacy:1")
            self.assertEqual(seen, ["02"]*4 + ["01"]*4)
            with self.assertRaises(asyncio.CancelledError):
                await rt.dispatch(tick, mode="full", worker_id="bot:pool:03:0")
            task = asyncio.create_task(asyncio.to_thread(rt.remote_probe, db, "02", 1))
            for _ in range(20):
                if db.jjc_account_checks.find_one({"state":"waiting"}):
                    break
                await asyncio.sleep(.05)
            rt.process_probe(db, "01")
            self.assertFalse(task.done())
            rt.process_probe(db, "02")
            self.assertEqual(await asyncio.wait_for(task, 3), "online")

    async def concurrent(self, db):
        from src.utils.tuilan_request import tuilan_request
        seen = []
        async def tick(**kwargs):
            await asyncio.to_thread(tuilan_request, rt.HISTORY, {})
            return {"processed": True, "result": {}}

        def capture(profile, url, params):
            seen.append(profile["ticket"])
            return {"code": 0, "data": []}
        with patch.object(rt, "request", capture), patch.object(rt, "database", return_value=db):
            await asyncio.gather(*(rt.dispatch(tick, mode="full", worker_id=f"bot:test:{i}")
                                   for i in range(2)))
        self.assertEqual(len(set(seen)), 2)
        self.assertIn("fake:ticket==", seen)
        from src.utils import tuilan_request as util
        profile = vault.open_profile(db.tuilan_rosters.find_one(), "02")
        with patch.object(util.cfg, "TICKET", "global-test", create=True):
            headers, _ = util.build_tuilan_request({}, profile=profile)
            self.assertEqual(headers["token"], profile["ticket"])
            self.assertEqual(headers["User-Agent"], profile["user_agent"])
            self.assertNotIn("Cookie", headers)


del _MongoTests
