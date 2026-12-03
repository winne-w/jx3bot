"""Check current QQ membership before an explicit group delivery."""
from __future__ import annotations

import asyncio

from nonebot import logger

from src.infra.qq_compat import convert_message_for_qq_official, is_qq_official_bot


class GroupDeliveryBlocked(RuntimeError):
    pass


async def send_group_msg(bot, **data):
    if is_qq_official_bot(bot):
        raw_gid = data.get("group_id") or data.get("group_openid")
        group_openid = str(raw_gid or "").strip()
        if not group_openid:
            logger.warning("群消息跳过: group_id={} reason=missing_group_openid", raw_gid)
            raise GroupDeliveryBlocked("missing group_openid")
        qq_msg = convert_message_for_qq_official(data.get("message", ""))
        try:
            return await bot.send_to_group(group_openid=group_openid, message=qq_msg)
        except Exception as exc:
            logger.warning(
                "群消息跳过: group_openid={} reason=qq_send_failed type={}",
                group_openid,
                type(exc).__name__,
            )
            raise GroupDeliveryBlocked("qq group delivery failed") from exc

    group_id = int(data["group_id"])
    try:
        groups = await asyncio.wait_for(bot.get_group_list(), timeout=5)
        if not isinstance(groups, list):
            raise ValueError("invalid group list")
        current = {int(row["group_id"]) for row in groups}
    except Exception as exc:
        logger.warning("群消息跳过: group_id={} reason=membership_unavailable type={}",
                       group_id, type(exc).__name__)
        raise GroupDeliveryBlocked("membership unavailable") from exc
    if group_id not in current:
        logger.warning("群消息跳过: group_id={} reason=not_in_group", group_id)
        raise GroupDeliveryBlocked("not in group")
    return await bot.send_group_msg(**data)
