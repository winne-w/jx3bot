"""Route private profile writes before NoneBot logs the incoming message."""
import re
from functools import wraps

_COMMAND = re.compile(r"\A/推栏账号配置[ \t]+(.+)\Z", re.S)
_PLAIN = re.compile(r"\A/推栏账号配置(?:[ \t]+[0-9]{2,32})?\Z")


def install(bot_type, callback):
    previous = bot_type.handle_event
    if getattr(previous, "_jjc_guard", False):
        return

    @wraps(previous)
    async def guarded(bot, event):
        try:
            if event.get_type() == "message":
                message = event.get_message()
                text = message.extract_plain_text().strip(" \r\n")
                if "推栏账号配置" in text and not _PLAIN.fullmatch(text):
                    match = _COMMAND.fullmatch(text)
                    if match and all(part.type == "text" for part in message):
                        await callback(bot, event, match.group(1))
                    return
        except Exception:
            # Do not fall through to the default logger with an unparsed credential.
            return
        return await previous(bot, event)

    guarded._jjc_guard = True
    bot_type.handle_event = guarded
