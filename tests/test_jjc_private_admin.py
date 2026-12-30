import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from src.services.jx3.jjc_private_admin import execute
from src.infra.jjc_private_access import authorized
from tests.test_jjc_roster_mongo import MongoTests as _MongoTests


class AccessTests(unittest.TestCase):
    def test_explicit_private_only(self):
        class Private:
            user_id = 123
        class C2C:
            author = SimpleNamespace(user_openid="openid")
        with patch("src.infra.jjc_private_access.PrivateMessageEvent", Private), \
             patch("src.infra.jjc_private_access.C2CMessageCreateEvent", C2C):
            self.assertTrue(authorized(Private(), [123], []))
            self.assertFalse(authorized(Private(), [], ["123"]))
            self.assertTrue(authorized(C2C(), [], ["openid"]))
            self.assertFalse(authorized(C2C(), ["openid"], []))
            self.assertFalse(authorized(SimpleNamespace(message_type="private", user_id=123), [123], []))
            event = Private()
            event.group_id = 9
            self.assertFalse(authorized(event, [123], []))

    def test_invalid_rejected_before_storage(self):
        for action, value in [("新增", "01 secret"), ("启用", "../03"), ("查看", "1"),
                              ("列表", "ticket=fake"), ("检查", "9"*33), ("配置", "０２")]:
            db = MagicMock()
            self.assertNotIn(value, execute(db, action, value))
            self.assertFalse(db.mock_calls)


@unittest.skipUnless(os.getenv("JJC_TEST_MONGOD"), "local mongod required")
class AdminMongoTests(_MongoTests):
    def exercise(self, db):
        db.tuilan_rosters.insert_one({"_id": "main", "revision": 1,
            "accounts": [{"id": "01", "enabled": True}, {"id": "02", "enabled": False}]})
        def cmd(action, key="02"):
            return execute(db, action, key, legacy=True)
        self.assertIn("原有", cmd("列表", ""))
        self.assertIn("原有", cmd("禁用", "01"))
        self.assertIn("不存在", cmd("查看", "05"))
        self.assertIn("已新增", cmd("新增", "03"))
        self.assertIn("已存在", cmd("新增", "03"))
        self.assertIn("禁用", cmd("查看", "03"))
        self.assertIn("未验证", cmd("启用"))
        col = db.tuilan_rosters
        with patch("src.services.jx3.jjc_private_admin.read_profile", side_effect=ValueError("secret")):
            self.assertIn("ticket=", cmd("配置"))
            self.assertNotIn("secret", cmd("检查"))
        with patch("src.services.jx3.jjc_private_admin.read_profile",
                   return_value=SimpleNamespace(version=3, ticket="secret")):
            self.assertIn("已绑定", cmd("配置"))
            self.assertIn("未重复", cmd("配置"))
            self.assertIn("完整", cmd("检查"))
            self.assertIn("未验证", cmd("启用"))
            col.update_one({"_id": "main"}, {"$set": {"verified.02": 3}})
            self.assertIn("已启用", cmd("启用"))
            self.assertIn("先禁用", cmd("配置"))
            self.assertIn("已禁用", cmd("禁用"))
            self.assertIn("未验证", cmd("启用"))
        with patch("src.services.jx3.jjc_private_admin.read_profile",
                   return_value=SimpleNamespace(version=2)):
            self.assertIn("过旧", cmd("配置"))
        with patch("src.services.jx3.jjc_private_admin.change", return_value=False):
            self.assertIn("重新查看", cmd("新增", "05"))
        self.assertNotIn("secret", str(col.find_one()))
        self.assertIn("排队", cmd("统计", ""))
        self.assertTrue(col.find_one()["accounts"][0]["enabled"])
        self.assertFalse(col.find_one()["accounts"][1]["enabled"])
        self.assertEqual(db.jjc_sync_state.count_documents({}), 0)


del _MongoTests
