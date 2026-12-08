from __future__ import annotations

from urllib.parse import urlencode
from typing import Any, Annotated, Callable

try:
    from nonebot.adapters import Bot, Event
except ImportError:  # pragma: no cover
    Bot = Any  # type: ignore[assignment,misc]
    Event = Any  # type: ignore[assignment,misc]
from nonebot.params import RegexGroup

from src.renderers.jx3.image import send_text
from src.services.jx3.exam import format_questions_reply


def register(
    keju_matcher: Any,
    *,
    jiaoyiget: Callable[..., Any],
) -> None:
    @keju_matcher.handle()
    async def handle_keju(
        bot: Bot, event: Event, foo: Annotated[tuple[Any, ...], RegexGroup()]
    ) -> None:
        subject = foo[0] if foo[0] is not None else foo[2]
        query = urlencode({"subject": subject, "limit": 20})
        data = await jiaoyiget(f"https://www.jx3api.com/exam/search?{query}")
        check_question = format_questions_reply(data)
        await send_text(bot, event, f"\n{check_question}", at_user=True)
