from __future__ import annotations

from typing import Any, Annotated, Callable

try:
    from nonebot.adapters import Bot, Event
except ImportError:  # pragma: no cover
    Bot = Any  # type: ignore[assignment,misc]
    Event = Any  # type: ignore[assignment,misc]
from nonebot.params import RegexGroup

from config import NEWS_API_URL
from src.infra.qq_compat import safe_bot_send
from src.services.jx3.announcements import format_time, parse_updates, parse_updateshuodong, parse_updatesnew


def register(
    huodong_matcher: Any,
    gengxin_matcher: Any,
    jigai_matcher: Any,
    *,
    jiaoyiget: Callable[..., Any],
    skill_records_url: str,
) -> None:
    @huodong_matcher.handle()
    async def handle_huodong(
        bot: Bot, event: Event, foo: Annotated[tuple[Any, ...], RegexGroup()]
    ) -> None:
        try:
            data = await jiaoyiget(NEWS_API_URL.replace("limit=3", "limit=50"))
            if not isinstance(data, dict) or data.get("error") or data.get("code") != 200:
                message = data.get("msg") if isinstance(data, dict) else None
                await safe_bot_send(bot, event, "查询公告失败：{}".format(message or "接口暂不可用，请稍后再试"))
                return
            records = parse_updateshuodong(data, keyword="活动")
            if not records:
                await safe_bot_send(bot, event, "未找活动相关公告")
                return

            msg_parts = ["【活动更新公告】"]
            for i, record in enumerate(records):
                formatted_time = format_time(record["time"])
                msg_parts.append(f"{i + 1}. {record['title']}")
                msg_parts.append(f"   发布时间: {formatted_time}")
                msg_parts.append(f"   查看原文: {record['url']}")
                if i < len(records) - 1:
                    msg_parts.append("─────────────")

            await safe_bot_send(bot, event, "\n".join(msg_parts))
        except Exception as exc:
            await safe_bot_send(bot, event, f"获取活动相关公告失败: {str(exc)[:100]}")

    @gengxin_matcher.handle()
    async def handle_gengxin(
        bot: Bot, event: Event, foo: Annotated[tuple[Any, ...], RegexGroup()]
    ) -> None:
        try:
            data = await jiaoyiget("https://www.jx3api.com/news/announce?limit=5")
            if not isinstance(data, dict) or data.get("error") or data.get("code") != 200:
                message = data.get("msg") if isinstance(data, dict) else None
                await safe_bot_send(bot, event, "查询公告失败：{}".format(message or "接口暂不可用，请稍后再试"))
                return
            records = parse_updatesnew(data, keyword="版本")
            if not records:
                await safe_bot_send(bot, event, "未找到版本更新公告")
                return

            msg_parts = ["【版本更新公告】"]
            for i, record in enumerate(records):
                formatted_time = format_time(record["time"])
                msg_parts.append(f"{i + 1}. {record['title']}")
                msg_parts.append(f"   发布时间: {formatted_time}")
                msg_parts.append(f"   查看原文: {record['url']}")
                if i < len(records) - 1:
                    msg_parts.append("─────────────")

            await safe_bot_send(bot, event, "\n".join(msg_parts))
        except Exception as exc:
            await safe_bot_send(bot, event, f"版本更新公告失败: {str(exc)[:100]}")

    @jigai_matcher.handle()
    async def handle_jigai(
        bot: Bot, event: Event, foo: Annotated[tuple[Any, ...], RegexGroup()]
    ) -> None:
        try:
            data = await jiaoyiget(skill_records_url)
            if not isinstance(data, dict) or data.get("error") or data.get("code") != 200:
                message = data.get("msg") if isinstance(data, dict) else None
                await safe_bot_send(bot, event, "查询公告失败：{}".format(message or "接口暂不可用，请稍后再试"))
                return
            records = parse_updates(data, keyword="武学")
            if not records:
                await safe_bot_send(bot, event, "未找到最新的武学调整公告")
                return

            msg_parts = ["【最新武学调整】"]
            for i, record in enumerate(records):
                formatted_time = format_time(record["time"])
                msg_parts.append(f"{i + 1}. {record['title']}")
                msg_parts.append(f"   发布时间: {formatted_time}")
                msg_parts.append(f"   查看原文: {record['url']}")
                if i < len(records) - 1:
                    msg_parts.append("─────────────")

            await safe_bot_send(bot, event, "\n".join(msg_parts))
        except Exception as exc:
            await safe_bot_send(bot, event, f"获取武学调整信息失败: {str(exc)[:100]}")
