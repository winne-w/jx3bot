from __future__ import annotations

from pathlib import Path
from typing import Any

from nonebot import logger
try:
    from nonebot.adapters import Bot, Event
except ImportError:  # pragma: no cover
    Bot = Any  # type: ignore[assignment,misc]
    Event = Any  # type: ignore[assignment,misc]
from nonebot.exception import FinishedException

from src.infra.qq_compat import build_bot_message, get_user_id, safe_bot_send

_GUIDE_DIR = Path(__file__).resolve().parents[3] / "data" / "usage_guide"
STEP1_IMAGE_PATH = _GUIDE_DIR / "step1_open_settings.jpg"
STEP2_IMAGE_PATH = _GUIDE_DIR / "step2_enable_permissions.jpg"

STEP1_TEXT = (
    "📖【机器人使用说明（1/2）】\n"
    "为让机器人免 @ 直接识别群内聊天指令并正常推送消息，请本群【群主】使用最新版手机 QQ 按以下两步开启权限：\n\n"
    "👉 第一步：在群聊或群成员列表中点击机器人「一十七」头像进入资料卡，点击右上角齿轮【⚙️设置】图标（如图红圈处）。"
)

STEP2_TEXT = (
    "📖【机器人使用说明（2/2）】\n"
    "👉 第二步：进入设置页面后开启以下两项（如图）：\n"
    "1. 点击「机器人可获取的群聊消息范围」→ 选择「获取群内全部消息」（开启后群友直接发指令即可，无需每次 @机器人）；\n"
    "2. 打开「机器人主动在群聊内发言」开关（开启后才能接收开服、日常、竞技排名等定时推送）。\n\n"
    "💡 设置完成后，管理员发送「/绑定 服务器名」（如：/绑定 唯我独尊）即可开始使用，发送「帮助」可查看全部功能菜单！"
)


def _read_guide_image(path: Path) -> bytes | None:
    try:
        if path.is_file():
            return path.read_bytes()
    except Exception as exc:
        logger.warning("读取使用说明图片失败: path={} err={}", path, exc)
    return None


async def send_usage_guide(bot: Bot, event: Event) -> None:
    uid = get_user_id(event)
    step1_bytes = _read_guide_image(STEP1_IMAGE_PATH)
    step2_bytes = _read_guide_image(STEP2_IMAGE_PATH)

    msg1 = build_bot_message(
        bot,
        text=STEP1_TEXT,
        image=step1_bytes,
        user_id=uid,
        at_user=False,
    )
    msg2 = build_bot_message(
        bot,
        text=STEP2_TEXT,
        image=step2_bytes,
        user_id=uid,
        at_user=False,
    )
    await safe_bot_send(bot, event, msg1)
    await safe_bot_send(bot, event, msg2)


def register(usage_matcher: Any) -> None:
    @usage_matcher.handle()
    async def handle_usage_guide(bot: Bot, event: Event) -> None:
        try:
            await send_usage_guide(bot, event)
        except FinishedException:
            raise
        except Exception as exc:
            logger.exception("发送使用说明失败: {}", exc)
            await safe_bot_send(bot, event, f"{STEP1_TEXT}\n\n{STEP2_TEXT}")
