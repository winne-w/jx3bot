from __future__ import annotations

import os
import re
import types
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import config
from src.infra.group_delivery import GroupDeliveryBlocked, send_group_msg
from src.infra.qq_compat import (
    build_bot_message,
    convert_message_for_qq_official,
    ensure_qq_adapter_compat,
    get_group_id,
    get_user_id,
    is_admin_user,
    is_onebot_bot,
    is_qq_official_bot,
    safe_bot_send,
    select_bot_for_group,
    select_bot_for_user,
    send_private_message_compat,
)


def _make_fake_qq_bot(self_id: str = "1020304050") -> MagicMock:
    from nonebot.adapters.qq import Bot as QQBot
    from nonebot.adapters.qq.config import BotInfo

    adapter = MagicMock()
    adapter.get_name.return_value = "QQ"
    bot_info = BotInfo(id=self_id, token="tok", secret="sec")
    bot = QQBot(adapter=adapter, self_id=self_id, bot_info=bot_info)
    bot.send_to_group = AsyncMock(return_value={"id": "sent_group_msg_1"})
    bot.send_to_c2c = AsyncMock(return_value={"id": "sent_c2c_msg_1"})
    return bot  # type: ignore[return-value]


class OfficialQQAdapterCompatTests(unittest.IsolatedAsyncioTestCase):
    def test_ensure_qq_adapter_compat_registers_group_message_create(self) -> None:
        import nonebot.adapters.qq.event as qq_event
        from nonebot.adapters.qq import Adapter as QQAdapter
        from nonebot.adapters.qq.models import Dispatch

        self.assertTrue(ensure_qq_adapter_compat())
        self.assertIn("GROUP_MESSAGE_CREATE", qq_event.EVENT_CLASSES)
        self.assertTrue(hasattr(qq_event, "GroupMessageCreateEvent"))

        payload = Dispatch(
            id="evt_001",
            type="GROUP_MESSAGE_CREATE",
            data={
                "id": "qq_msg_id_999",
                "content": "  /战绩 梦江南 张三",
                "timestamp": "2026-12-03T20:00:00+08:00",
                "group_id": "legacy_group_id_should_not_win",
                "group_openid": "7F8A9B0C1D2E3F4A5B6C7D8E9F0A1B2C",
                "author": {
                    "id": "internal_author_id",
                    "member_openid": "A1B2C3D4E5F60718293A4B5C6D7E8F90",
                },
            },
        )
        event = QQAdapter.payload_to_event(payload)
        self.assertIsInstance(event, qq_event.GroupMessageCreateEvent)
        self.assertFalse(event.is_tome())
        self.assertEqual(event.get_user_id(), "A1B2C3D4E5F60718293A4B5C6D7E8F90")
        self.assertEqual(get_user_id(event), "A1B2C3D4E5F60718293A4B5C6D7E8F90")
        self.assertEqual(get_group_id(event), "7F8A9B0C1D2E3F4A5B6C7D8E9F0A1B2C")
        self.assertEqual(event.get_plaintext(), "/战绩 梦江南 张三")

    async def test_qq_bot_passive_send_and_reply_seq_fallback(self) -> None:
        from nonebot.adapters.qq import Adapter as QQAdapter
        from nonebot.adapters.qq.models import Dispatch

        ensure_qq_adapter_compat()
        qq_bot = _make_fake_qq_bot()
        self.assertTrue(is_qq_official_bot(qq_bot))
        self.assertFalse(is_onebot_bot(qq_bot))

        payload = Dispatch(
            id="evt_002",
            type="GROUP_MESSAGE_CREATE",
            data={
                "id": "qq_msg_id_555",
                "content": " 竞技排名 拆分",
                "timestamp": "2026-12-03T20:05:00+08:00",
                "group_openid": "GROUP_OPENID_SPLIT_TEST",
                "author": {
                    "id": "u1",
                    "member_openid": "MEMBER_OPENID_SPLIT_TEST",
                },
            },
        )
        event = QQAdapter.payload_to_event(payload)

        # Send 8 messages (simulating 竞技排名 拆分): first 5 use passive msg_id + msg_seq 1..5,
        # messages 6..8 fall back to proactive send_to_group without msg_id.
        for idx in range(1, 9):
            await safe_bot_send(qq_bot, event, f"part-{idx}")

        self.assertEqual(qq_bot.send_to_group.await_count, 8)
        calls = qq_bot.send_to_group.await_args_list
        for seq in range(1, 6):
            kwargs = calls[seq - 1].kwargs
            self.assertEqual(kwargs["group_openid"], "GROUP_OPENID_SPLIT_TEST")
            self.assertEqual(kwargs["msg_id"], "qq_msg_id_555")
            self.assertEqual(kwargs["msg_seq"], seq)

        for idx in range(5, 8):
            kwargs = calls[idx].kwargs
            self.assertEqual(kwargs["group_openid"], "GROUP_OPENID_SPLIT_TEST")
            self.assertIsNone(kwargs.get("msg_id"))
            self.assertIsNone(kwargs.get("msg_seq"))

    def test_is_admin_user_supports_numeric_qq_and_32char_openid(self) -> None:
        openid = "A1B2C3D4E5F60718293A4B5C6D7E8F90"
        other_openid = "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF"

        with patch.dict(os.environ, {"ADMIN_OPENIDS": openid}, clear=False):
            self.assertTrue(is_admin_user(595910443, admin_qq_list=[595910443]))
            self.assertTrue(is_admin_user("595910443", admin_qq_list=[595910443]))
            self.assertTrue(is_admin_user(openid, admin_qq_list=[595910443]))
            self.assertFalse(is_admin_user(other_openid, admin_qq_list=[595910443]))
            self.assertFalse(is_admin_user("", admin_qq_list=[595910443]))
            self.assertFalse(is_admin_user(None, admin_qq_list=[595910443]))

    def test_build_bot_message_adapts_for_qq_official_vs_onebot(self) -> None:
        from nonebot.adapters.onebot.v11 import Message as OBMessage

        qq_bot = _make_fake_qq_bot()
        ob_bot = AsyncMock()  # Legacy mock bots default to OneBot path
        self.assertTrue(is_onebot_bot(ob_bot))
        self.assertFalse(is_qq_official_bot(ob_bot))

        qq_msg = build_bot_message(
            qq_bot,
            text="   查询结果",
            image=b"png-raw-bytes",
            user_id="MEMBER_OPENID_1",
            at_user=True,
        )
        seg_types = [seg.type for seg in qq_msg]
        self.assertEqual(seg_types, ["text", "file_image"])
        self.assertEqual(qq_msg[0].data["text"], "   查询结果")

        qq_at_all = build_bot_message(qq_bot, text=" 集合打本", at_all=True)
        self.assertEqual(qq_at_all.extract_plain_text(), "【全体提醒】 集合打本")

        ob_msg = build_bot_message(
            ob_bot,
            text="   查询结果",
            image=b"png-raw-bytes",
            user_id="595910443",
            at_user=True,
        )
        self.assertIsInstance(ob_msg, OBMessage)
        self.assertEqual([seg.type for seg in ob_msg], ["at", "text", "image"])
        self.assertEqual(str(ob_msg[0].data["qq"]), "595910443")

    async def test_multi_bot_selection_and_private_message_compat(self) -> None:
        qq_bot = _make_fake_qq_bot("102030")
        ob_bot = AsyncMock()
        ob_bot.send_private_msg = AsyncMock(return_value={"message_id": 88})
        bots = {"3676161887": ob_bot, "102030": qq_bot}

        # By default (ONEBOT_PUSH_ENABLED=0), personal QQ targets return None; Official QQ targets return qq_bot
        self.assertIsNone(select_bot_for_group("12345678", bots=bots))
        self.assertIs(select_bot_for_group("7F8A9B0C1D2E3F4A5B6C7D8E9F0A1B2C", bots=bots), qq_bot)
        self.assertIsNone(select_bot_for_user(595910443, bots=bots))
        self.assertIs(select_bot_for_user("A1B2C3D4E5F60718293A4B5C6D7E8F90", bots=bots), qq_bot)

        # When ONEBOT_PUSH_ENABLED=1 is explicitly enabled, legacy numeric targets route to ob_bot
        with patch.dict(os.environ, {"ONEBOT_PUSH_ENABLED": "1"}, clear=False):
            self.assertIs(select_bot_for_group("12345678", bots=bots), ob_bot)
            self.assertIs(select_bot_for_user(595910443, bots=bots), ob_bot)

        await send_private_message_compat(ob_bot, "595910443", "hello onebot")
        ob_bot.send_private_msg.assert_awaited_once_with(user_id=595910443, message="hello onebot")

        await send_private_message_compat(qq_bot, "A1B2C3D4E5F60718293A4B5C6D7E8F90", "hello qq")
        qq_bot.send_to_c2c.assert_awaited_once_with(
            openid="A1B2C3D4E5F60718293A4B5C6D7E8F90",
            message="hello qq",
        )

    async def test_group_delivery_supports_both_onebot_and_qq_official(self) -> None:
        # OneBot path: checks get_group_list then calls send_group_msg
        ob_bot = AsyncMock()
        ob_bot.get_group_list.return_value = [{"group_id": 10001}]
        ob_bot.send_group_msg.return_value = {"message_id": 1}
        res_ob = await send_group_msg(ob_bot, group_id=10001, message="hi group")
        self.assertEqual(res_ob, {"message_id": 1})
        ob_bot.send_group_msg.assert_awaited_once_with(group_id=10001, message="hi group")

        # QQ Official path: uses group_openid without int() crash or get_group_list
        qq_bot = _make_fake_qq_bot()
        group_openid = "7F8A9B0C1D2E3F4A5B6C7D8E9F0A1B2C"
        res_qq = await send_group_msg(
            qq_bot,
            group_id=group_openid,
            message="[CQ:at,qq=USER123] 价格提醒：故梦",
        )
        self.assertEqual(res_qq, {"id": "sent_group_msg_1"})
        qq_bot.send_to_group.assert_awaited_once_with(
            group_openid=group_openid,
            message="价格提醒：故梦",
        )

        # QQ Official failure raises GroupDeliveryBlocked
        qq_bot_fail = _make_fake_qq_bot()
        qq_bot_fail.send_to_group.side_effect = RuntimeError("openapi forbidden")
        with self.assertRaises(GroupDeliveryBlocked):
            await send_group_msg(qq_bot_fail, group_id=group_openid, message="test")

        # OneBot Message image conversion for QQ Official
        from nonebot.adapters.onebot.v11 import MessageSegment as OBMessageSegment

        converted = convert_message_for_qq_official(OBMessageSegment.image(b"raw-img"))
        self.assertEqual([seg.type for seg in converted], ["file_image"])


class ConfigRegexSlashAndWhitespaceCompatTests(unittest.TestCase):
    def test_regex_patterns_preserve_identical_capture_tuples_with_slash_and_spaces(self) -> None:
        cases = [
            ("烟花查询", "烟花 张三", "  /烟花 张三"),
            ("烟花查询", "烟花 梦江南 张三", " /烟花 梦江南 张三 "),
            ("奇遇查询", "奇遇 梦江南 张三", "  /奇遇 梦江南 张三"),
            ("装备查询", "装备 唯我独尊 桃桃白糖 PVP", "  /装备 唯我独尊 桃桃白糖 PVP"),
            ("在线查询", "在线 梦江南 张三", " /在线 梦江南 张三"),
            ("竞技查询", "战绩 梦江南 张三", " /战绩 梦江南 张三"),
            ("副本查询", "副本 梦江南 张三", " /副本 梦江南 张三"),
            ("骗子查询", "骗子 1234567", " /骗子 1234567"),
            ("科举答题", "答题 李白", " /答题 李白"),
            ("技改", "技改", " /技改 "),
            ("更新", "更新", " /更新 "),
            ("活动", "活动", " /活动 "),
            ("百战查询", "百战 梦江南 张三", " /百战 梦江南 张三 "),
            ("交易行查询", "交易行 梦江南 五行石", " /交易行 梦江南 五行石"),
            ("名片查询", "名片 梦江南 张三", " /名片 梦江南 张三"),
            ("资历查询", "资历 梦江南 张三", " /资历 梦江南 张三"),
            ("资历选择", "2", "  2  "),
            ("竞技排名", "竞技排名 拆分 缓存心法", " /竞技排名 拆分 缓存心法 "),
            ("提醒", "提醒 209912312359 打本", " /提醒 209912312359 打本 "),
            ("提醒所有人", "提醒所有人 209912312359 攻防集合", " /提醒所有人 209912312359 攻防集合 "),
            ("提醒列表", "提醒列表", " /提醒列表 "),
            ("取消提醒", "取消提醒", " /取消提醒 "),
        ]
        for pattern_key, plain_cmd, slash_cmd in cases:
            with self.subTest(pattern_key=pattern_key, plain_cmd=plain_cmd):
                pattern = config.REGEX_PATTERNS[pattern_key]
                m_plain = re.match(pattern, plain_cmd)
                m_slash = re.match(pattern, slash_cmd)
                self.assertIsNotNone(m_plain, f"plain command failed: {plain_cmd!r}")
                self.assertIsNotNone(m_slash, f"slash command failed: {slash_cmd!r}")
                assert m_plain is not None and m_slash is not None
                self.assertEqual(m_plain.groups(), m_slash.groups())


class NapCatMonitorDualAdapterIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def test_qq_official_bot_does_not_mask_napcat_disconnect_and_toggle_disables_check(self) -> None:
        from tests.test_napcat_offline_email import _load_jobs

        qq_bot = _make_fake_qq_bot("1020304050")
        module, _ = _load_jobs(bots={"1020304050": qq_bot})

        # Default STATUS_MONITOR_NAPCAT_ENABLED=1: QQBot alone must NOT report NapCat ok!
        module.cfg.STATUS_MONITOR_NAPCAT_ENABLED = 1
        ok, code, detail = await module.check_napcat_connection_status()
        self.assertFalse(ok)
        self.assertEqual(code, "reverse_ws_disconnected")
        self.assertIn("NapCat", detail)

        # When NapCat is retired (STATUS_MONITOR_NAPCAT_ENABLED=0): cleanly disabled
        module.cfg.STATUS_MONITOR_NAPCAT_ENABLED = 0
        ok2, code2, detail2 = await module.check_napcat_connection_status()
        self.assertTrue(ok2)
        self.assertEqual(code2, "disabled")
        self.assertIn("已关闭", detail2)

    async def test_status_monitor_only_pushes_via_official_qq_bot_by_default(self) -> None:
        from tests.test_status_monitor_jobs_admin_notification import _FakeBot, _load_jobs

        ob_bot = _FakeBot()
        ob_bot.get_group_list = AsyncMock(return_value=[{"group_id": 12345}])
        qq_bot = _make_fake_qq_bot("1020304050")

        module = _load_jobs(
            admin_qq=[10001],
            bots={"3676161887": ob_bot, "1020304050": qq_bot},
        )
        # Default production setting: ONEBOT_PUSH_ENABLED=0 (personal QQ push removed)
        module.cfg.ONEBOT_PUSH_ENABLED = 0
        with patch("src.infra.qq_compat._app_config", module.cfg):
            module.cfg.ADMIN_OPENIDS = ["ADMIN_OPENID_32CHARS_00000000001"]
            module.BOT_INITIALIZED = False

            await module.notify_jjc_ranking_failure(None, "测试仅官方机器人告警")
            ob_bot.send_private_msg.assert_not_awaited()
            qq_bot.send_to_c2c.assert_awaited_once_with(
                openid="ADMIN_OPENID_32CHARS_00000000001",
                message="竞技排名定时任务统计失败：测试仅官方机器人告警",
            )

            # Daily GTE push skips legacy numeric group 12345 and ONLY sends to Official QQ group_openid
            group_openid = "GROUP_OPENID_32CHARS_00000000009"
            module.group_config_repo.load = AsyncMock(
                return_value={
                    "12345": {"servers": "梦江南", "日常推送": True},
                    group_openid: {"servers": "梦江南", "日常推送": True},
                }
            )
            module.get_gte_data = AsyncMock(
                return_value={"data": {"date": "2026-12-03", "week": "四", "war": "英雄一线天"}}
            )
            with patch.object(module.asyncio, "sleep", new=AsyncMock()):
                await module.push_daily_gte()

            ob_bot.send_group_msg.assert_not_awaited()
            qq_bot.send_to_group.assert_awaited_once()
            self.assertEqual(qq_bot.send_to_group.await_args.kwargs["group_openid"], group_openid)

    async def test_usage_guide_command_sends_two_image_guide_messages(self) -> None:
        from src.plugins.jx3bot_handlers.usage_guide import (
            STEP1_IMAGE_PATH,
            STEP2_IMAGE_PATH,
            send_usage_guide,
        )

        self.assertTrue(STEP1_IMAGE_PATH.is_file(), f"missing {STEP1_IMAGE_PATH}")
        self.assertTrue(STEP2_IMAGE_PATH.is_file(), f"missing {STEP2_IMAGE_PATH}")

        from nonebot.adapters.qq import Adapter as QQAdapter
        from nonebot.adapters.qq.models import Dispatch

        ensure_qq_adapter_compat()
        qq_bot = _make_fake_qq_bot("1906609196")
        qq_event = QQAdapter.payload_to_event(
            Dispatch(
                id="evt_guide_1",
                s=1,
                op=0,
                t="GROUP_MESSAGE_CREATE",
                d={
                    "id": "msg_guide_1",
                    "content": " 使用说明",
                    "timestamp": "2026-12-03T23:00:00+08:00",
                    "group_openid": "GROUP_OPENID_TEST_GUIDE",
                    "author": {
                        "id": "USER_OPENID_TEST_GUIDE",
                        "member_openid": "USER_OPENID_TEST_GUIDE",
                    },
                },
            )
        )
        await send_usage_guide(qq_bot, qq_event)
        self.assertEqual(qq_bot.send_to_group.await_count, 2)
        msg1 = qq_bot.send_to_group.await_args_list[0].kwargs["message"]
        msg2 = qq_bot.send_to_group.await_args_list[1].kwargs["message"]
        self.assertTrue(any(seg.type == "file_image" for seg in msg1))
        self.assertTrue(any(seg.type == "file_image" for seg in msg2))
        self.assertIn("第一步", str(msg1))
        self.assertIn("获取群内全部消息", str(msg2))
        self.assertIn("机器人主动在群聊内发言", str(msg2))


class ConfigManagerMyIdAndOpenIdAdminTests(unittest.IsolatedAsyncioTestCase):
    async def test_my_id_command_and_openid_admin_permission(self) -> None:
        from tests.test_config_manager import _FinishedSignal, _load_config_manager

        module = _load_config_manager()
        qq_bot = _make_fake_qq_bot("1020304050")
        qq_event = types.SimpleNamespace(
            group_openid="GROUP_OPENID_SANDBOX_1",
            get_user_id=lambda: "MEMBER_OPENID_SANDBOX_1",
        )

        with self.assertRaises(_FinishedSignal) as ctx:
            await module.handle_my_id(qq_bot, qq_event)
        reply_text = str(ctx.exception.message)
        self.assertIn("QQ官方 (qq)", reply_text)
        self.assertIn("user_id: MEMBER_OPENID_SANDBOX_1", reply_text)
        self.assertIn("group_id: GROUP_OPENID_SANDBOX_1", reply_text)

        # Non-admin openid gets clean permission denied (no int() ValueError)
        with self.assertRaises(_FinishedSignal) as denied_ctx:
            await module.handle_admin_help(qq_event)
        self.assertEqual(denied_ctx.exception.message, "您没有权限查看管理帮助")

        # Configured ADMIN_OPENIDS grants admin access
        with patch.dict(os.environ, {"ADMIN_OPENIDS": "MEMBER_OPENID_SANDBOX_1"}, clear=False):
            with self.assertRaises(_FinishedSignal) as ok_ctx:
                await module.handle_admin_help(qq_event)
            self.assertIn("管理员命令帮助", str(ok_ctx.exception.message))
            self.assertIn("/我的ID", str(ok_ctx.exception.message))

    def test_build_qq_nonebot_init_kwargs_from_simple_credentials_and_qq_bots_json(self) -> None:
        from nonebot.adapters.qq.config import Config as QQAdapterConfig
        from nonebot.compat import type_validate_python
        from src.infra.qq_compat import build_qq_nonebot_init_kwargs

        fake_cfg = types.SimpleNamespace(QQ_APP_ID="10001", QQ_APP_SECRET="sec_abc", QQ_IS_SANDBOX=0)
        kwargs = build_qq_nonebot_init_kwargs(env={}, app_config=fake_cfg)
        validated = type_validate_python(QQAdapterConfig, kwargs)
        self.assertFalse(validated.qq_is_sandbox)
        self.assertEqual(len(validated.qq_bots), 1)
        self.assertEqual(validated.qq_bots[0].id, "10001")
        self.assertEqual(validated.qq_bots[0].token, "")
        self.assertEqual(validated.qq_bots[0].secret, "sec_abc")
        self.assertTrue(validated.qq_bots[0].intent.c2c_group_at_messages)
        self.assertFalse(validated.qq_bots[0].intent.guilds)

        # QQ_BOTS JSON missing 'token' in 1.6.7 is auto-filled cleanly
        kwargs_json = build_qq_nonebot_init_kwargs(
            env={"QQ_BOTS": '[{"id":"20002","secret":"sec_xyz"}]', "QQ_IS_SANDBOX": "true"},
            app_config=fake_cfg,
        )
        validated_json = type_validate_python(QQAdapterConfig, kwargs_json)
        self.assertTrue(validated_json.qq_is_sandbox)
        self.assertEqual(validated_json.qq_bots[0].id, "20002")
        self.assertEqual(validated_json.qq_bots[0].token, "")
        self.assertTrue(validated_json.qq_bots[0].intent.c2c_group_at_messages)


if __name__ == "__main__":
    unittest.main()
