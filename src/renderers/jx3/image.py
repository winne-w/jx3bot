from __future__ import annotations

from typing import Any

from jinja2 import Environment
from nonebot import logger

from src.infra.qq_compat import build_bot_message, get_user_id, safe_bot_send
from src.infra.screenshot import jietu


def apply_filters(env: Environment, filters: dict[str, Any] | None) -> None:
    if not filters:
        return
    for name, fn in filters.items():
        env.filters[name] = fn


async def render_template_image(
    env: Environment,
    template_name: str,
    context: dict[str, Any],
    *,
    width: int,
    height: int | str = "ck",
) -> bytes:
    if template_name == "装备查询.html":
        from src.renderers.jx3.equipment_icons import prepare_equipment_icons
        context = await prepare_equipment_icons(context)
    template = env.get_template(template_name)
    html_content = template.render(**context)
    return await jietu(html_content, width, height)


async def send_image(
    bot: Any,
    event: Any,
    image_bytes: bytes,
    *,
    at_user: bool = False,
    prefix: str | None = None,
) -> None:
    uid = get_user_id(event) if at_user else None
    message = build_bot_message(
        bot,
        text=prefix or "",
        image=image_bytes,
        user_id=uid or None,
        at_user=bool(at_user and uid),
    )
    await safe_bot_send(bot, event, message)


async def send_text(
    bot: Any,
    event: Any,
    text: str,
    *,
    at_user: bool = False,
) -> None:
    uid = get_user_id(event) if at_user else None
    message = build_bot_message(
        bot,
        text=text,
        user_id=uid or None,
        at_user=bool(at_user and uid),
    )
    await safe_bot_send(bot, event, message)


async def render_and_send_template_image(
    bot: Any,
    event: Any,
    *,
    env: Environment,
    template_name: str,
    context: dict[str, Any],
    width: int,
    height: int | str = "ck",
    at_user: bool = True,
    prefix: str | None = "   查询结果",
) -> None:
    try:
        image_bytes = await render_template_image(
            env,
            template_name,
            context,
            width=width,
            height=height,
        )
        await send_image(bot, event, image_bytes, at_user=at_user, prefix=prefix)
    except Exception:
        logger.exception("render_and_send_template_image failed: template={}", template_name)
        raise
