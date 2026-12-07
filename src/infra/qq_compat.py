from __future__ import annotations

import base64
import inspect
import json
import os
import re
from typing import Any, Dict, Iterable, List, Optional

try:
    import config as _app_config
except Exception:  # pragma: no cover
    _app_config = None  # type: ignore[assignment]


def ensure_qq_adapter_compat() -> bool:
    """Register GroupMessageCreateEvent on nonebot-adapter-qq==1.6.7 if absent.

    Returns True when nonebot.adapters.qq is installed and GROUP_MESSAGE_CREATE is ready.
    """
    for proxy_env_key in ("NO_PROXY", "no_proxy"):
        current_no_proxy = os.environ.get(proxy_env_key, "")
        if current_no_proxy:
            existing_hosts = [h.strip() for h in current_no_proxy.split(",") if h.strip()]
            for qq_host in ("bots.qq.com", "api.sgroup.qq.com", "sandbox.api.sgroup.qq.com", ".qq.com"):
                if qq_host not in existing_hosts:
                    existing_hosts.append(qq_host)
            os.environ[proxy_env_key] = ",".join(existing_hosts)

    try:
        import nonebot.adapters.qq.event as qq_event
    except ImportError:
        return False

    if not hasattr(qq_event, "GroupMessageCreateEvent"):
        class GroupMessageCreateEvent(qq_event.GroupAtMessageCreateEvent):  # type: ignore[misc]
            __type__ = "GROUP_MESSAGE_CREATE"  # type: ignore[assignment]
            to_me: bool = False
            group_id: Optional[str] = None

        qq_event.GroupMessageCreateEvent = GroupMessageCreateEvent  # type: ignore[attr-defined]
        qq_event.EVENT_CLASSES["GROUP_MESSAGE_CREATE"] = GroupMessageCreateEvent
    elif "GROUP_MESSAGE_CREATE" not in qq_event.EVENT_CLASSES:
        qq_event.EVENT_CLASSES["GROUP_MESSAGE_CREATE"] = qq_event.GroupMessageCreateEvent  # type: ignore[attr-defined]
    return True


def is_qq_official_bot(bot: Any) -> bool:
    """Return True when bot is an official QQ adapter Bot instance."""
    if bot is None:
        return False
    try:
        from nonebot.adapters.qq import Bot as QQBot

        if isinstance(bot, QQBot):
            return True
    except ImportError:
        pass

    bot_module = getattr(type(bot), "__module__", "") or ""
    if isinstance(bot_module, str):
        if bot_module.startswith("nonebot.adapters.qq"):
            return True
        if bot_module.startswith("unittest.mock"):
            return False

    adapter = getattr(bot, "adapter", None)
    adapter_mod = getattr(type(adapter), "__module__", "") or ""
    if isinstance(adapter_mod, str) and adapter_mod.startswith("unittest.mock"):
        return False
    get_name = getattr(adapter, "get_name", None)
    if callable(get_name) and not inspect.iscoroutinefunction(get_name):
        try:
            name = get_name()
            if inspect.iscoroutine(name):
                name.close()
                return False
            if name == "QQ":
                return True
        except Exception:
            pass
    return False


def is_onebot_bot(bot: Any) -> bool:
    """Return True when bot is an OneBot V11 bot (including legacy test mocks)."""
    if bot is None:
        return False
    return not is_qq_official_bot(bot)


def get_adapter_label(bot: Any) -> str:
    return "qq" if is_qq_official_bot(bot) else "onebot"


def get_user_id(event: Any) -> str:
    """Extract normalized string user_id across OneBot V11, QQ Official, and test stubs."""
    if event is None:
        return ""
    uid = getattr(event, "user_id", None)
    if uid is not None:
        text = str(uid).strip()
        if text:
            return text
    getter = getattr(event, "get_user_id", None)
    if callable(getter) and not inspect.iscoroutinefunction(getter):
        try:
            resolved = getter()
            if inspect.iscoroutine(resolved):
                resolved.close()
            elif resolved is not None:
                return str(resolved).strip()
        except Exception:
            pass
    author = getattr(event, "author", None)
    if author is not None:
        for attr in ("member_openid", "user_openid", "id"):
            val = getattr(author, attr, None)
            if val is not None and str(val).strip():
                return str(val).strip()
    return ""


def get_group_id(event: Any) -> Optional[str]:
    """Extract normalized group identifier (group_openid for QQ Official, group_id for OneBot)."""
    if event is None:
        return None
    group_openid = getattr(event, "group_openid", None)
    if group_openid is not None and str(group_openid).strip():
        return str(group_openid).strip()
    group_id = getattr(event, "group_id", None)
    if group_id is not None and str(group_id).strip():
        return str(group_id).strip()
    return None


def is_group_event(event: Any) -> bool:
    return get_group_id(event) is not None


def _iter_id_tokens(source: Any) -> Iterable[str]:
    if source is None:
        return ()
    if isinstance(source, str):
        return [part.strip() for part in source.split(",") if part.strip()]
    if isinstance(source, int):
        return [str(source)]
    try:
        tokens: List[str] = []
        for item in source:
            if item is None:
                continue
            for sub in str(item).split(","):
                cleaned = sub.strip()
                if cleaned:
                    tokens.append(cleaned)
        return tokens
    except TypeError:
        return ()


def is_admin_user(
    user_id: Any,
    admin_qq_list: Any = None,
    admin_openids: Any = None,
) -> bool:
    """Check admin permission safely for both numeric QQ IDs and 32-char QQ Official openids."""
    if user_id is None:
        return False
    uid_str = str(user_id).strip()
    if not uid_str:
        return False
    if uid_str.isdigit():
        uid_normalized = str(int(uid_str))
    else:
        uid_normalized = uid_str

    allowed: set[str] = set()
    qq_source = (
        getattr(_app_config, "ADMIN_QQ", None)
        if admin_qq_list is None
        else admin_qq_list
    )
    openid_source = (
        getattr(_app_config, "ADMIN_OPENIDS", None)
        if admin_openids is None
        else admin_openids
    )

    sources: List[Any] = [qq_source, openid_source]
    if admin_qq_list is None:
        sources.append(os.getenv("ADMIN_QQ", ""))
    if admin_openids is None:
        sources.append(os.getenv("ADMIN_OPENIDS", ""))

    for src in sources:
        for token in _iter_id_tokens(src):
            allowed.add(token)
            if token.isdigit():
                allowed.add(str(int(token)))

    return uid_str in allowed or uid_normalized in allowed


def normalize_group_id_for_bot(bot: Any, group_id: Any) -> Any:
    """Return int group_id for OneBot numeric groups (preserving legacy call signatures) or str for openids."""
    gid_str = str(group_id).strip()
    if is_onebot_bot(bot) and gid_str.isdigit():
        return int(gid_str)
    return gid_str


def convert_message_for_qq_official(message: Any) -> Any:
    """Convert str, bytes, or OneBot Message/MessageSegment into QQ Official message payload."""
    from nonebot.adapters.qq import Message as QQMessage
    from nonebot.adapters.qq import MessageSegment as QQMessageSegment

    if isinstance(message, (QQMessage, QQMessageSegment)):
        return message

    if isinstance(message, (bytes, bytearray)):
        return QQMessage(QQMessageSegment.file_image(bytes(message)))

    if isinstance(message, str):
        cleaned = message
        if "[CQ:at,qq=all]" in cleaned:
            cleaned = cleaned.replace("[CQ:at,qq=all]", "【全体提醒】")
        cleaned = re.sub(r"\[CQ:at,qq=[^\]]+\]\s*", "", cleaned)
        return cleaned

    seg_type = getattr(message, "type", None)
    seg_data = getattr(message, "data", None)
    if isinstance(seg_type, str) and isinstance(seg_data, dict):
        segments = [message]
    elif hasattr(message, "__iter__"):
        segments = list(message)
    else:
        return str(message)

    qq_msg = QQMessage()
    for seg in segments:
        s_type = getattr(seg, "type", None)
        s_data = getattr(seg, "data", None) or {}
        if s_type == "text":
            text_val = str(s_data.get("text", ""))
            if text_val:
                qq_msg += QQMessageSegment.text(text_val)
        elif s_type == "at":
            if str(s_data.get("qq", "")) == "all":
                qq_msg += QQMessageSegment.text("【全体提醒】")
        elif s_type == "image":
            file_val = s_data.get("file")
            if isinstance(file_val, (bytes, bytearray)):
                qq_msg += QQMessageSegment.file_image(bytes(file_val))
            elif isinstance(file_val, str) and file_val.startswith("base64://"):
                raw_bytes = base64.b64decode(file_val[len("base64://"):])
                qq_msg += QQMessageSegment.file_image(raw_bytes)
            elif isinstance(file_val, str) and file_val.startswith(("http://", "https://")):
                qq_msg += QQMessageSegment.image(file_val)
        elif isinstance(seg, str):
            qq_msg += QQMessageSegment.text(seg)
    return qq_msg if len(qq_msg) > 0 else str(message)


def build_bot_message(
    bot: Any,
    *,
    text: str = "",
    image: Optional[Any] = None,
    user_id: Optional[Any] = None,
    at_user: bool = False,
    at_all: bool = False,
) -> Any:
    """Build an adapter-native message for either QQ Official Bot or OneBot V11 Bot."""
    if is_qq_official_bot(bot):
        from nonebot.adapters.qq import Message as QQMessage
        from nonebot.adapters.qq import MessageSegment as QQMessageSegment

        msg = QQMessage()
        final_text = text or ""
        if at_all and "【全体提醒】" not in final_text:
            final_text = f"【全体提醒】{final_text}"
        if final_text:
            msg += QQMessageSegment.text(final_text)
        if image is not None:
            if isinstance(image, (bytes, bytearray)):
                msg += QQMessageSegment.file_image(bytes(image))
            elif isinstance(image, str):
                if image.startswith("base64://"):
                    msg += QQMessageSegment.file_image(base64.b64decode(image[len("base64://"):]))
                else:
                    msg += QQMessageSegment.image(image)
        return msg

    from nonebot.adapters.onebot.v11 import Message as OBMessage
    from nonebot.adapters.onebot.v11 import MessageSegment as OBMessageSegment

    msg = OBMessage()
    if at_all:
        msg += OBMessageSegment.at("all")
    elif at_user and user_id is not None and str(user_id).strip():
        uid_val: Any = int(user_id) if str(user_id).strip().isdigit() else str(user_id).strip()
        msg += OBMessageSegment.at(uid_val)
    if text:
        msg += OBMessage(text)
    if image is not None:
        msg += OBMessageSegment.image(image)
    return msg


async def _send_qq_proactive(bot: Any, event: Any, qq_message: Any) -> tuple[bool, Any]:
    gid = get_group_id(event)
    if gid and hasattr(bot, "send_to_group"):
        return True, await bot.send_to_group(group_openid=gid, message=qq_message)
    uid = get_user_id(event)
    if uid and hasattr(bot, "send_to_c2c"):
        return True, await bot.send_to_c2c(openid=uid, message=qq_message)
    return False, None


async def safe_bot_send(bot: Any, event: Any, message: Any) -> Any:
    """Send a reply via bot.send, falling back to proactive group/c2c send on QQ Official
    when _reply_seq >= 5 or passive reply fails (e.g. >5min msg_id expiry)."""
    if is_qq_official_bot(bot):
        qq_message = convert_message_for_qq_official(message)
        reply_seq = getattr(event, "_reply_seq", 0)
        force_proactive = bool(getattr(event, "_proactive_fallback", False)) or (
            isinstance(reply_seq, int) and reply_seq >= 5
        )
        if force_proactive:
            sent, result = await _send_qq_proactive(bot, event, qq_message)
            if sent:
                return result
        try:
            return await bot.send(event, qq_message)
        except Exception as exc:
            sent, result = await _send_qq_proactive(bot, event, qq_message)
            if sent:
                try:
                    setattr(event, "_proactive_fallback", True)
                except Exception:
                    pass
                try:
                    from nonebot import logger

                    logger.warning(
                        "QQ passive reply failed ({}), fell back to proactive send",
                        exc,
                    )
                except Exception:
                    pass
                return result
            raise

    return await bot.send(event, message)


# Alias requested in spec
send_with_fallback = safe_bot_send


def get_connected_bots() -> Dict[str, Any]:
    """Return currently connected bots dict safely."""
    try:
        from nonebot import get_driver

        bots = getattr(get_driver(), "bots", None)
        if isinstance(bots, dict):
            return dict(bots)
    except Exception:
        pass
    return {}


def get_onebot_bots(bots: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    source = get_connected_bots() if bots is None else bots
    return {bid: b for bid, b in source.items() if is_onebot_bot(b)}


def get_qq_official_bots(bots: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    source = get_connected_bots() if bots is None else bots
    return {bid: b for bid, b in source.items() if is_qq_official_bot(b)}


def is_onebot_push_enabled(app_config: Any = None) -> bool:
    """Return True only when legacy personal-QQ (OneBot V11) proactive push is explicitly enabled."""
    env_val = os.environ.get("ONEBOT_PUSH_ENABLED")
    if env_val is not None and str(env_val).strip() != "":
        return str(env_val).strip().lower() in ("1", "true", "yes")
    cfg = _app_config if app_config is None else app_config
    if cfg is not None and hasattr(cfg, "ONEBOT_PUSH_ENABLED"):
        try:
            return bool(int(getattr(cfg, "ONEBOT_PUSH_ENABLED", 0) or 0))
        except (TypeError, ValueError):
            return False
    return False


def _select_bot_for_target_id(
    target_id: Any,
    *,
    preferred_bot_id: Optional[str] = None,
    adapter_hint: Optional[str] = None,
    bots: Optional[Dict[str, Any]] = None,
    app_config: Any = None,
) -> Optional[Any]:
    connected = get_connected_bots() if bots is None else bots
    if not connected:
        return None

    id_str = str(target_id or "").strip()
    hint = (adapter_hint or "").strip().lower()
    is_legacy_onebot_target = hint == "onebot" or (not hint and bool(id_str) and id_str.isdigit())
    onebot_allowed = is_onebot_push_enabled(app_config)

    if is_legacy_onebot_target and not onebot_allowed:
        return None

    if preferred_bot_id and preferred_bot_id in connected:
        cand = connected[preferred_bot_id]
        if is_qq_official_bot(cand) and not is_legacy_onebot_target:
            return cand
        if is_onebot_bot(cand) and is_legacy_onebot_target and onebot_allowed:
            return cand

    if hint == "qq" or (not hint and id_str and not id_str.isdigit()):
        qq_bots = get_qq_official_bots(connected)
        if qq_bots:
            return next(iter(qq_bots.values()))
        return None

    if is_legacy_onebot_target and onebot_allowed:
        ob_bots = get_onebot_bots(connected)
        if ob_bots:
            return next(iter(ob_bots.values()))
        return None

    return None


def select_bot_for_group(
    group_id: Any,
    preferred_bot_id: Optional[str] = None,
    adapter_hint: Optional[str] = None,
    bots: Optional[Dict[str, Any]] = None,
    app_config: Any = None,
) -> Optional[Any]:
    return _select_bot_for_target_id(
        group_id,
        preferred_bot_id=preferred_bot_id,
        adapter_hint=adapter_hint,
        bots=bots,
        app_config=app_config,
    )


def select_bot_for_user(
    user_id: Any,
    preferred_bot_id: Optional[str] = None,
    adapter_hint: Optional[str] = None,
    bots: Optional[Dict[str, Any]] = None,
    app_config: Any = None,
) -> Optional[Any]:
    return _select_bot_for_target_id(
        user_id,
        preferred_bot_id=preferred_bot_id,
        adapter_hint=adapter_hint,
        bots=bots,
        app_config=app_config,
    )


async def send_private_message_compat(
    bot: Any,
    user_id: Any,
    message: Any,
) -> Any:
    """Send a proactive C2C / private message across QQ Official and OneBot V11."""
    if is_qq_official_bot(bot):
        qq_msg = convert_message_for_qq_official(message)
        return await bot.send_to_c2c(openid=str(user_id).strip(), message=qq_msg)

    uid_str = str(user_id).strip()
    uid_arg: Any = int(uid_str) if uid_str.isdigit() else uid_str
    return await bot.send_private_msg(user_id=uid_arg, message=message)


DEFAULT_QQ_GROUP_C2C_INTENT: Dict[str, bool] = {
    "c2c_group_at_messages": True,
    "guilds": False,
    "guild_members": False,
    "guild_messages": False,
    "guild_message_reactions": False,
    "direct_message": False,
    "at_messages": False,
    "message_audit": False,
}


def build_qq_nonebot_init_kwargs(
    env: Optional[Dict[str, str]] = None,
    app_config: Any = None,
) -> Dict[str, Any]:
    """Build nonebot.init() kwargs for nonebot-adapter-qq from env or runtime_config.json.

    Supports both:
    - QQ_BOTS JSON array (auto-filling 'token': '' required by nonebot-adapter-qq==1.6.7 and default group/c2c intent)
    - Simple QQ_APP_ID + QQ_APP_SECRET from environment or config/runtime_config.json
    """
    environ = os.environ if env is None else env
    cfg = _app_config if app_config is None else app_config
    kwargs: Dict[str, Any] = {}

    raw_driver = (environ.get("DRIVER") or "").strip()
    if raw_driver and "~httpx" not in raw_driver and "~aiohttp" not in raw_driver:
        kwargs["driver"] = f"{raw_driver}+~httpx"

    raw_sandbox = environ.get("QQ_IS_SANDBOX")
    if raw_sandbox is not None and str(raw_sandbox).strip() != "":
        kwargs["qq_is_sandbox"] = str(raw_sandbox).strip().lower() in ("1", "true", "yes")
    elif cfg is not None and getattr(cfg, "QQ_IS_SANDBOX", None) is not None:
        kwargs["qq_is_sandbox"] = bool(int(getattr(cfg, "QQ_IS_SANDBOX", 0) or 0))

    bots: List[Dict[str, Any]] = []
    raw_qq_bots = (environ.get("QQ_BOTS") or "").strip()
    if raw_qq_bots:
        parsed = json.loads(raw_qq_bots)
        if isinstance(parsed, dict):
            parsed = [parsed]
        if isinstance(parsed, list):
            for entry in parsed:
                if not isinstance(entry, dict):
                    continue
                normalized = dict(entry)
                normalized.setdefault("token", "")
                if "intent" not in normalized or not isinstance(normalized["intent"], dict):
                    normalized["intent"] = dict(DEFAULT_QQ_GROUP_C2C_INTENT)
                bots.append(normalized)
    else:
        app_id = (environ.get("QQ_APP_ID") or getattr(cfg, "QQ_APP_ID", "") or "").strip()
        app_secret = (environ.get("QQ_APP_SECRET") or getattr(cfg, "QQ_APP_SECRET", "") or "").strip()
        if app_id and app_secret:
            bots.append(
                {
                    "id": app_id,
                    "token": "",
                    "secret": app_secret,
                    "intent": dict(DEFAULT_QQ_GROUP_C2C_INTENT),
                }
            )

    if bots:
        kwargs["qq_bots"] = bots
    return kwargs
