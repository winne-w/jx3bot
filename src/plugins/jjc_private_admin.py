"""Private-only management. Do not pass message content to logs or exception handlers."""
import asyncio

import config
from nonebot import on_command
from nonebot.adapters import Event
from nonebot.params import CommandArg

from src.infra.jjc_private_access import authorized
from src.services.jx3.jjc_private_admin import ACTIONS, execute


def register(action):
    name = "推栏同步统计" if action == "统计" else "推栏账号" + action
    matcher = on_command(name, priority=4, block=True)

    @matcher.handle()
    async def handle(event: Event, args=CommandArg()):
        if not authorized(event, config.ADMIN_QQ, getattr(config, "ADMIN_OPENIDS", ())):
            return
        if any(segment.type != "text" for segment in args):
            await matcher.finish("仅支持纯文本命令和数字编号，请勿发送凭据。")
            return
        key = args.extract_plain_text().strip()
        try:
            reply = await asyncio.to_thread(execute, None, action, key, bool(getattr(config, "TICKET", None)))
        except Exception:
            reply = "账号服务暂不可用，请先查询最新状态，勿重复提交。"
        while len(reply) > 1200:
            pos = reply.rfind("\n", 0, 1200)
            if pos <= 0:
                break
            await matcher.send(reply[:pos])
            reply = reply[pos + 1:]
        await matcher.finish(reply)


for operation in ACTIONS:
    register(operation)
