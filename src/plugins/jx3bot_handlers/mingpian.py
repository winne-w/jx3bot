from __future__ import annotations

import os
from typing import Any, Annotated

import aiofiles
try:
    from nonebot.adapters import Bot, Event
except ImportError:  # pragma: no cover
    Bot = Any  # type: ignore[assignment,misc]
    Event = Any  # type: ignore[assignment,misc]
from nonebot.params import RegexGroup

from config import TOKEN, API_URLS
from src.infra.qq_compat import get_group_id
from src.renderers.jx3.image import send_image, send_text
from src.services.jx3.command_context import (
    CommandContextError,
    fetch_jx3api_or_raise,
    resolve_server_and_name,
)
from src.services.jx3.mingpian import download_avatar_if_needed, extract_avatar_meta
from src.utils.defget import get_image


def register(mingpian_matcher: Any) -> None:
    @mingpian_matcher.handle()
    async def mingpianxiu_to_image(
        bot: Bot, event: Event, foo: Annotated[tuple[Any, ...], RegexGroup()]
    ) -> None:
        try:
            qufu, role_name = await resolve_server_and_name(foo, group_id=get_group_id(event))
        except CommandContextError as exc:
            await send_text(bot, event, exc.message, at_user=exc.at_user)
            return

        mingpian_files = await get_image(qufu, role_name, free="1")

        if mingpian_files:
            latest_file = mingpian_files[0]
            try:
                async with aiofiles.open(latest_file, "rb") as f:
                    image_bytes = await f.read()
                await send_image(bot, event, image_bytes, at_user=True, prefix="   查询结果")
            except Exception as e:
                await send_text(bot, event, f"   发送图片失败: {str(e)}", at_user=True)
            return

        try:
            items = await fetch_jx3api_or_raise(
                url=API_URLS["名片查询"],
                server=qufu,
                name=role_name,
                token=TOKEN,
            )
        except CommandContextError as exc:
            await send_text(bot, event, exc.message, at_user=True)
            return

        avatar_url, image_name = extract_avatar_meta(items, server=qufu, role_name=role_name)
        img = await download_avatar_if_needed(avatar_url, image_name)
        if not img:
            await send_text(bot, event, "   查询结果为空：未获取到名片图片", at_user=True)
            return
        await send_image(bot, event, img, at_user=True, prefix="   查询结果")
