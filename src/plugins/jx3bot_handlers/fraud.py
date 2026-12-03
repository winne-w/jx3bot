from __future__ import annotations

from typing import Any, Annotated, Callable
from urllib.parse import urlencode

try:
    from nonebot.adapters import Bot, Event
except ImportError:  # pragma: no cover
    Bot = Any  # type: ignore[assignment,misc]
    Event = Any  # type: ignore[assignment,misc]
from nonebot.params import RegexGroup

from src.renderers.jx3.image import send_text
from src.services.jx3.fraud import format_scammer_reply


def register(
    pianzi_matcher: Any,
    *,
    get: Callable[..., Any],
    token: str,
) -> None:
    @pianzi_matcher.handle()
    async def handle_pianzi(
        bot: Bot, event: Event, foo: Annotated[tuple[Any, ...], RegexGroup()]
    ) -> None:
        uid = foo[0] if foo[0] is not None else foo[2]
        if not (uid.isascii() and uid.isdecimal() and 6 <= len(uid) <= 10 and 100000 <= int(uid) <= 4000000000):
            await send_text(bot, event, "\n请输入正确的角色UID（100000～4000000000）", at_user=True)
            return

        params = {"uid": uid}
        if foo[0] is None:
            params["server"] = foo[1]
        query = urlencode(params)
        data = await get(f"https://www.jx3api.com/fraud/detail?{query}", token=token)
        formatted_reply = format_scammer_reply(data)
        await send_text(bot, event, f"\n{formatted_reply}", at_user=True)
