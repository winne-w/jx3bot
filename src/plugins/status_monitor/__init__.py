import asyncio
import config as cfg
from nonebot import get_driver, logger
from nonebot.plugin import require

require("nonebot_plugin_apscheduler")

from src.infra.email_notify import send_email_via_163
from src.infra.qq_compat import (
    is_onebot_bot,
    is_onebot_push_enabled,
    select_bot_for_user,
    send_private_message_compat,
)
from src.utils.tuilan_auth_alert import clear_runtime_handlers, register_alert_handlers
from . import commands as _commands  # noqa: F401
from . import jobs as _jobs  # noqa: F401

driver = get_driver()

log_startup = _jobs.log_startup
set_bot_initialized = _jobs.set_bot_initialized

__all__ = ["driver", "init", "log_startup", "set_bot_initialized"]


async def _send_admin_qq_alert(message: str) -> bool:
    bots = getattr(get_driver(), "bots", None) or {}
    if not bots:
        return False

    admin_qqs = list(getattr(cfg, "ADMIN_QQ", []) or []) if is_onebot_push_enabled(cfg) else []
    admin_openids = list(getattr(cfg, "ADMIN_OPENIDS", []) or [])
    targets = []
    for item in admin_qqs:
        s = str(item).strip()
        if s:
            targets.append((int(s) if s.isdigit() else s, "onebot" if s.isdigit() else "qq"))
    for openid in admin_openids:
        s = str(openid).strip()
        if s:
            targets.append((s, "qq"))

    if not targets:
        return False

    sent_any = False
    for admin_id, hint in targets:
        target_bot = select_bot_for_user(admin_id, adapter_hint=hint, bots=bots)
        if target_bot is None:
            continue
        try:
            await send_private_message_compat(target_bot, admin_id, message)
            sent_any = True
        except Exception as exc:
            logger.warning(f"status_monitor 私聊管理员 {admin_id} 失败: {exc}")
    return sent_any


@driver.on_startup
async def init() -> None:
    _jobs.reset_napcat_monitor_start()
    register_alert_handlers(
        async_qq_sender=_send_admin_qq_alert,
        sync_email_sender=send_email_via_163,
        loop=asyncio.get_running_loop(),
    )
    _jobs.log_startup()


@driver.on_shutdown
async def shutdown() -> None:
    clear_runtime_handlers()


@driver.on_bot_connect
async def _on_bot_connect(bot) -> None:
    if is_onebot_bot(bot):
        _jobs.set_bot_initialized(True)
