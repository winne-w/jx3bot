from __future__ import annotations

from typing import Any

from jinja2 import Environment
from nonebot import logger
try:
    from nonebot.adapters import Bot, Event
except ImportError:  # pragma: no cover
    Bot = Any  # type: ignore[assignment,misc]
    Event = Any  # type: ignore[assignment,misc]

from config import API_URLS, TOKEN
from src.infra.jx3api_get import has_server_catalog, idget
from src.infra.qq_compat import get_group_id, get_user_id
from src.renderers.jx3.image import render_template_image, send_image, send_text
from src.services.jx3.baizhan import (
    parse_role_baizhan_data,
)
from src.services.jx3.baizhan_skill_icons import build_skill_icon_index
from src.services.jx3.command_context import api_error_text
from src.services.jx3.group_binding import get_server_by_group
from src.services.jx3.query_context import build_baizhan_spec, build_role_baizhan_spec
from src.services.jx3.server_resolver import resolve_master_server_name
from src.utils.defget import get
from src.utils.random_text import suijitext


def register(baizhan_matcher: Any, env: Environment) -> None:
    @baizhan_matcher.handle()
    async def baizhan_to_image(bot: Bot, event: Event) -> None:
        message_text = event.get_plaintext().strip()
        args = message_text.split()
        if args and args[0].lstrip("/") == "百战":
            args[0] = "百战"
        uid = get_user_id(event) or None
        gid = get_group_id(event)
        logger.info(
            "百战查询收到请求: user_id={} group_id={} message_text={} args={}",
            uid,
            gid,
            message_text,
            args,
        )
        if len(args) in (2, 3):
            if len(args) == 2:
                role_name = args[1]
                server = await get_server_by_group(gid or "")
                logger.info(
                    "百战查询使用群绑定区服: group_id={} bound_server={} role_name={}",
                    gid,
                    server,
                    role_name,
                )
                if not server:
                    logger.warning(
                        "百战查询群未绑定区服: group_id={} role_name={}",
                        gid,
                        role_name,
                    )
                    await send_text(
                        bot,
                        event,
                        "本群未绑定服务器，请先绑定服务器或使用：百战 服务器 角色名",
                        at_user=False,
                    )
                    return
            else:
                server, role_name = args[1], args[2]
                logger.info(
                    "百战查询使用显式区服: group_id={} raw_server={} role_name={}",
                    gid,
                    server,
                    role_name,
                )

            if not await has_server_catalog():
                logger.warning(
                    "百战查询区服文件不可用，直接使用输入区服: group_id={} server={} role_name={}",
                    gid,
                    server,
                    role_name,
                )
            elif not await idget(server):
                logger.info(
                    "百战查询区服首次校验失败，尝试主服解析: group_id={} raw_server={} role_name={}",
                    gid,
                    server,
                    role_name,
                )
                resolved_server = await resolve_master_server_name(server)
                if resolved_server != server:
                    logger.info(
                        "百战查询主服解析命中: group_id={} raw_server={} resolved_server={} role_name={}",
                        gid,
                        server,
                        resolved_server,
                        role_name,
                    )
                    server = resolved_server
                else:
                    logger.warning(
                        "百战查询主服解析未命中: group_id={} raw_server={} role_name={}",
                        gid,
                        server,
                        role_name,
                    )

            if await has_server_catalog() and not await idget(server):
                logger.warning(
                    "百战查询区服校验最终失败: group_id={} final_server={} role_name={} message_text={}",
                    gid,
                    server,
                    role_name,
                    message_text,
                )
                await send_text(bot, event, "   查询结果:请输入正确的服务器！", at_user=True)
                return

            items = await get(
                API_URLS["百战查询"],
                server=server,
                name=role_name,
                token=TOKEN,
            )
            if items.get("msg") != "success":
                await send_text(bot, event, api_error_text(items), at_user=True)
                return

            role_result = parse_role_baizhan_data(items, skill_icon_index=build_skill_icon_index())
            spec = build_role_baizhan_spec(result=role_result, random_text=suijitext())
            image_bytes = await render_template_image(
                env, spec.template_name, spec.context, width=spec.width, height=spec.height
            )
            await send_image(bot, event, image_bytes, at_user=True, prefix=spec.prefix or "   查询结果")
            return

        if len(args) != 1:
            await send_text(bot, event, "   用法: 百战 / 百战 角色名 / 百战 服务器 角色名", at_user=True)
            return

        await send_text(bot, event, "   查询结果:官方接口暂未提供百战总览，请使用：百战 角色名", at_user=True)
