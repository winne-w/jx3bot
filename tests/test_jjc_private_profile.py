import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

from src.infra import jjc_profile_vault as vault
from src.infra.jjc_account_source import AccountProfile
from src.services.jx3.jjc_private_admin import execute, save_message
from tests.test_jjc_roster_mongo import MongoTests as _MongoTests

FORM = "02\nticket=fake:ticket==\ndeviceid=fake/device==\nplatform=android\nUA=Test Agent/1.2"


class InputTests(unittest.TestCase):
    def test_bad_format(self):
        for bad in ("02", "02\nticket= ", "02\nUA=x\nua=y", "02\nextra=x",
                    FORM + "\nticket=duplicate", FORM.replace("ticket=", "other="),
                    FORM.replace("02", "02/"), FORM + "\x00", FORM.replace("android", ""),
                    FORM + "x"*17000, FORM.replace("UA=", "ua=\t")):
            db = MagicMock()
            self.assertNotIn("fake", save_message(db, bad))
            self.assertFalse(db.mock_calls)

    def test_disabled_only(self):
        db = MagicMock()
        db.tuilan_rosters.find_one.return_value = {"revision": 1, "accounts": [{"id": "02", "enabled": True}]}
        self.assertIn("禁用", save_message(db, FORM))
        db.tuilan_rosters.update_one.assert_not_called()


class ProfileMongoTests(_MongoTests):
    def exercise(self, db):
        col = db.tuilan_rosters
        col.insert_one({"_id": "main", "revision": 1, "accounts": [
            {"id": "01", "enabled": False}, {"id": "02", "enabled": False},
            {"id": "03", "enabled": False}]})
        with tempfile.TemporaryDirectory() as tmp, patch.object(vault, "ROOT", Path(tmp)/"private"):
            self.assertIn("原有", save_message(db, FORM.replace("02", "01"), True))
            self.assertIn("已保存", save_message(db, FORM.replace("\n", "\r\n")))
            doc = col.find_one()
            for term in ("fake", "android", "Test Agent"):
                self.assertNotIn(term, str(doc))
            data = vault.open_profile(doc, "02")
            self.assertEqual((data["ticket"],data["deviceid"],data["user_agent"]),
                             ("fake:ticket==","fake/device==","Test Agent/1.2"))
            child = """from pathlib import Path
import sys
from src.infra import jjc_profile_vault as vault
vault.ROOT = Path(sys.argv[1])
record = {'profiles': {'02': 1}, 'sealed': {'02': sys.stdin.buffer.read()}}
assert vault.open_profile(record, '02')['ticket'] == 'fake:ticket=='
"""
            subprocess.run([sys.executable, "-B", "-c", child, str(vault.ROOT)],
                           input=doc["sealed"]["02"], check=True, timeout=20)
            self.assertIn("完整", execute(db, "检查", "02"))
            self.assertIn("未验证", execute(db, "启用", "02"))
            self.assertIn("未变化", save_message(db, FORM))
            self.assertEqual(doc, col.find_one())
            self.assertIn("版本 2", save_message(db, FORM+"x"))
            with patch("src.services.jx3.jjc_private_admin.change", return_value=False):
                self.assertIn("变化", save_message(db, FORM))
            doc = col.find_one()
            doc["sealed"]["03"] = doc["sealed"]["02"]
            doc["profiles"]["03"] = 2
            with self.assertRaises(ValueError):
                vault.open_profile(doc, "03")
            saved = col.find_one()
            key = vault.ROOT/"master.key"
            self.assertEqual(key.stat().st_mode & 0o777, 0o600)
            key.unlink()
            self.assertIn("不可用", save_message(db, FORM))
            self.assertIn("不可用", save_message(db, "02\nticket=changed"))
            self.assertIn("不可用", save_message(db, FORM.replace("02","03")))
            self.assertFalse(key.exists())
            self.assertEqual(saved,col.find_one())


class PartialTests(_MongoTests):
    def exercise(self, db):
        col = db.tuilan_rosters
        col.insert_one({"_id": "main", "revision": 1, "accounts": [
            {"id": "02", "enabled": False}, {"id": "03", "enabled": False}]})
        with tempfile.TemporaryDirectory() as tmp, patch.object(vault, "ROOT", Path(tmp)/"private"):
            original = col.find_one()
            self.assertIn("首次", save_message(db, "02\nticket=x"))
            self.assertEqual(original, col.find_one())
            self.assertFalse(vault.ROOT.exists())
            self.assertIn("已保存", save_message(db, FORM))
            col.update_one({}, {"$set": {"verified.02": 1, "health.02": {"version": 1}}})
            original = col.find_one()
            self.assertIn("未变化", save_message(db, "02\nticket=fake:ticket=="))
            self.assertEqual(original, col.find_one())
            expected = vault.open_profile(original, "02")
            for mask in range(1, 16):
                lines = ["02"]
                for i, name in enumerate(("ticket", "deviceid", "platform", "ua")):
                    if mask & (1 << i):
                        value = f"fake-{mask}-{name}=="
                        lines.append(name + "=" + value)
                        expected["user_agent" if name == "ua" else name] = value
                reply = save_message(db, "\n".join(lines))
                self.assertIn("已保存", reply)
                self.assertNotIn("fake-", reply)
                doc = col.find_one()
                self.assertEqual(mask + 1, doc["profiles"]["02"])
                self.assertEqual(expected, vault.open_profile(doc, "02"))
                self.assertNotIn("02", doc["verified"])
                self.assertNotIn("02", doc["health"])
            with patch("src.services.jx3.jjc_private_admin.load_roster", return_value=original):
                self.assertIn("变化", save_message(db, "02\nua=stale"))
            self.assertEqual(doc, col.find_one())
            col.update_one({}, {"$set": {"profiles.03": 3}})
            old = AccountProfile("03", 3, "test", "device", "android", "Test Agent")
            stale = AccountProfile("03", 2, "test", "wrong", "android", "Test Agent")
            with patch("src.services.jx3.jjc_private_admin.read_profile", return_value=stale):
                self.assertIn("不一致", save_message(db, "03\nticket=updated"))
            with patch("src.services.jx3.jjc_private_admin.read_profile", return_value=old):
                self.assertIn("版本 4", save_message(db, "03\nticket=updated"))
                self.assertEqual("device", vault.open_profile(col.find_one(), "03")["deviceid"])


del _MongoTests
