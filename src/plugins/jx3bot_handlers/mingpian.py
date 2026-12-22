from __future__ import annotations

from typing import Any, Annotated

try:
    from nonebot.adapters import Bot, Event
except ImportError:  # pragma: no cover
    Bot = Any  # type: ignore[assignment,misc]
    Event = Any  # type: ignore[assignment,misc]
from nonebot.params import RegexGroup

import config as cfg
from config import API_URLS
from src.infra.jx3api_get import get as jx3api_get
from src.infra.qq_compat import get_group_id
from src.renderers.jx3.image import send_image, send_text
from src.services.jx3.command_context import (
    CommandContextError,
    fetch_jx3api_or_raise,
    resolve_server_and_name,
)
from src.services.jx3.mingpian import (
    EMPTY_RESULT_TEXT,
    fetch_tuilan_card_image,
    resolve_mingpian_image,
)
from src.utils.tuilan_request import tuilan_request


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

        async def fetch_tuilan() -> bytes | None:
            return await fetch_tuilan_card_image(
                server=qufu,
                role_name=role_name,
                aes_key=getattr(cfg, "TUILAN_CARD_AES_KEY", "") or "",
                aes_iv=getattr(cfg, "TUILAN_CARD_AES_IV", "") or "",
                role_meta_urls=(API_URLS.get("装备查询", ""), API_URLS.get("竞技查询", "")),
                indicator_url=API_URLS.get("推栏角色指标", ""),
                card_preset_url=API_URLS.get("推栏名片预设", ""),
                jx3api_get=jx3api_get,
                tuilan_post=tuilan_request,
                token=getattr(cfg, "TOKEN", None),
                ticket=getattr(cfg, "TICKET", None),
            )

        async def fetch_card() -> dict[str, Any] | None:
            return await fetch_jx3api_or_raise(
                url=API_URLS["名片查询"],
                server=qufu,
                name=role_name,
                token=getattr(cfg, "TOKEN", None),
            )

        img, error_text = await resolve_mingpian_image(
            server=qufu,
            role_name=role_name,
            fetch_tuilan=fetch_tuilan,
            fetch_card=fetch_card,
            error_types=(CommandContextError,),
        )
        if not img:
            await send_text(bot, event, error_text or EMPTY_RESULT_TEXT, at_user=True)
            return
        try:
            await send_image(bot, event, img, at_user=True, prefix="   查询结果")
        except Exception as e:
            await send_text(bot, event, f"   发送图片失败: {str(e)}", at_user=True)
