"""Run in an isolated container with the production NoneBot adapters. Never send messages."""
import asyncio
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import nonebot
from nonebot.adapters.onebot.v11 import Bot as OneBot
from nonebot.adapters.qq import Bot as QQBot
from nonebot.adapters.onebot.v11 import PrivateMessageEvent, GroupMessageEvent, Message
from nonebot.adapters.qq.event import C2CMessageCreateEvent
from nonebot.adapters.qq.event import FriendAuthor

nonebot.init()
plugin = nonebot.load_plugin("src.plugins.jjc_private_admin")
assert plugin and len(plugin.matcher) == 13
mod = plugin.module


async def smoke():
    private = PrivateMessageEvent.construct(user_id=123, message_type="private")
    group = GroupMessageEvent.construct(user_id=123, group_id=42)
    other = PrivateMessageEvent.construct(user_id=124, message_type="private")
    c2c = C2CMessageCreateEvent.construct(author=FriendAuthor.construct(user_openid="test-openid"))
    with patch.object(mod.config, "ADMIN_QQ", [123]), patch.object(
        mod.config, "ADMIN_OPENIDS", ["test-openid"], create=True
    ), patch.object(mod, "execute", return_value="safe") as service:
        for matcher in plugin.matcher:
            handler = matcher.handlers[0].call
            with patch.object(matcher, "finish", new_callable=AsyncMock) as finish:
                for event in (group, other):
                    await handler(event, Message("02"))
                finish.assert_not_awaited()
                service.assert_not_called()
                for event in (private, c2c):
                    await handler(event, Message("02"))
                assert service.call_count == finish.await_count == 2
                assert finish.await_args.args == ("safe",)
                service.reset_mock()
    print("private-admin 13 commands, 2 adapters, 52 checks OK")


async def ingress():
    marker = "FAKE_PRIVATE_MARKER_748"
    form = "/推栏账号配置 02\nticket=" + marker + "==\ndeviceid=TESTID==\nplatform=android\nua=Test Agent"
    stream = io.StringIO()
    sink = nonebot.logger.add(stream, level="TRACE")
    def event(cls, uid, text):
        if cls is C2CMessageCreateEvent:
            author = FriendAuthor.model_construct(user_openid=uid, id=uid)
            return cls.model_construct(id="1", content=text, author=author, attachments=[])
        return cls.model_construct(user_id=uid, post_type="message", message_id=1,
                                   message=Message(text), original_message=Message(text))
    try:
        with patch.object(mod.config, "ADMIN_QQ", [123]), patch.object(
            mod.config, "ADMIN_OPENIDS", ["test-openid"], create=True
        ), patch.object(mod, "save_message", return_value="safe") as save:
            for adapter, cls, uid in [(OneBot, PrivateMessageEvent, 123),
                                      (QQBot, C2CMessageCreateEvent, "test-openid")]:
                bot = SimpleNamespace(send=AsyncMock())
                await adapter.handle_event(bot, event(cls, uid, form))
                assert save.call_count == 1 and bot.send.await_count == 1
                assert marker in save.call_args.args[1]
                assert bot.send.await_args.args[1] == "safe"
                await adapter.handle_event(bot, event(cls, "124", form))
                await adapter.handle_event(bot, event(cls, uid, "reply " + form))
                await OneBot.handle_event(bot, event(GroupMessageEvent, 123, form))
                assert save.call_count == 1 and bot.send.await_count == 1
                partial = "\n".join(form.splitlines()[:2])
                await adapter.handle_event(bot, event(cls, uid, partial))
                assert save.call_count == 2 and bot.send.await_count == 2
                assert save.call_args.args[1] == partial.split(" ", 1)[1]
                save.side_effect = RuntimeError(marker)
                await adapter.handle_event(bot, event(cls, uid, form))
                assert marker not in bot.send.await_args.args[1]
                save.reset_mock(side_effect=True)
    finally:
        nonebot.logger.remove(sink)
    assert marker not in stream.getvalue()
    print("private ingress: two adapters, denial and exception checks OK")


if __name__ == "__main__":
    asyncio.run(smoke())
    asyncio.run(ingress())
