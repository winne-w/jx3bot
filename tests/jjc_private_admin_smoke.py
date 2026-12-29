"""Run in an isolated container with the production NoneBot adapters. Never send messages."""
import asyncio
from unittest.mock import AsyncMock, patch

import nonebot
from nonebot.adapters.onebot.v11 import PrivateMessageEvent, GroupMessageEvent, Message
from nonebot.adapters.qq.event import C2CMessageCreateEvent
from nonebot.adapters.qq.event import FriendAuthor

nonebot.init()
plugin = nonebot.load_plugin("src.plugins.jjc_private_admin")
assert plugin and len(plugin.matcher) == 8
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
    print("private-admin 8 commands, 2 adapters, 32 checks OK")


if __name__ == "__main__":
    asyncio.run(smoke())
