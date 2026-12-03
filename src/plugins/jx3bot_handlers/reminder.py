from __future__ import annotations

import time
import uuid
from datetime import datetime
from typing import Any

from nonebot import get_driver, on_regex, require
try:
    from nonebot.adapters import Bot, Event
except ImportError:  # pragma: no cover
    Bot = Any  # type: ignore[assignment,misc]
    Event = Any  # type: ignore[assignment,misc]
from nonebot.exception import FinishedException
from nonebot.log import logger
from nonebot.matcher import Matcher
from nonebot.params import RegexGroup
from nonebot.rule import Rule

from src.infra.group_delivery import send_group_msg
from src.infra.mongo import get_db as _get_db
from src.infra.qq_compat import (
    build_bot_message,
    get_adapter_label,
    get_group_id,
    get_user_id,
    is_onebot_push_enabled,
    normalize_group_id_for_bot,
    select_bot_for_group,
)
from src.storage.mongo_repos.reminder_repo import ReminderRepo

CANCEL_TIMEOUT_SECONDS = 45
JOB_ID_PREFIX = "group_reminder:"

CANCEL_SESSIONS: dict[str, dict[str, Any]] = {}


def _repo() -> ReminderRepo:
    return ReminderRepo(db=_get_db())


scheduler = require("nonebot_plugin_apscheduler").scheduler
_driver = get_driver()


@_driver.on_startup
async def _restore_reminder_jobs() -> None:
    reminders_by_group = await load_reminders()
    now = time.time()
    restored = 0

    for reminders in reminders_by_group.values():
        for reminder in reminders:
            if reminder.get("status") != "pending":
                continue

            remind_at_str = reminder.get("remind_at", "")
            remind_at_dt = _parse_remind_at(remind_at_str)
            if remind_at_dt is None:
                rid = reminder.get("reminder_id") or reminder.get("id")
                logger.warning(f"提醒时间格式非法，跳过恢复: reminder_id={rid}")
                continue

            run_date = remind_at_dt if remind_at_dt.timestamp() > now else datetime.now()
            _schedule_reminder_job(reminder["reminder_id"], run_date)
            restored += 1

    if restored:
        logger.info(f"提醒任务恢复完成，共恢复 {restored} 条")


def _parse_remind_at(remind_at: str) -> datetime | None:
    try:
        normalized = remind_at.strip()
        if len(normalized) == 12:
            normalized = f"{normalized}00"
        return datetime.strptime(normalized, "%Y%m%d%H%M%S")
    except ValueError:
        return None


def _job_id(reminder_id: str) -> str:
    return f"{JOB_ID_PREFIX}{reminder_id}"


def _session_key(group_id: int | str, user_id: int | str) -> str:
    return f"{group_id}:{user_id}"


def _render_time(remind_at: str) -> str:
    parsed = _parse_remind_at(remind_at)
    if parsed is None:
        return remind_at
    return parsed.strftime("%Y-%m-%d %H:%M:%S")


async def load_reminders() -> dict[str, list[dict[str, Any]]]:
    return await _repo().load_all_pending()


async def create_reminder(
    *,
    group_id: int | str,
    user_id: int | str,
    remind_at: str,
    message: str,
    mention_type: str,
    bot_id: str | None = None,
    adapter: str | None = None,
) -> dict[str, Any]:
    reminder: dict[str, Any] = {
        "reminder_id": uuid.uuid4().hex,
        "group_id": str(group_id),
        "creator_user_id": str(user_id),
        "mention_type": mention_type,
        "message": message,
        "remind_at": remind_at,
        "created_at": int(time.time()),
        "status": "pending",
    }
    if bot_id:
        reminder["bot_id"] = str(bot_id)
    if adapter:
        reminder["adapter"] = str(adapter)
    await _repo().insert(reminder)
    return reminder


async def get_group_pending_reminders(group_id: int | str) -> list[dict[str, Any]]:
    all_reminders = await _repo().load_by_group(group_id)
    pending = [item for item in all_reminders if item.get("status") == "pending"]
    pending.sort(key=lambda x: x.get("remind_at", ""))
    return pending


async def get_user_pending_reminders(group_id: int | str, user_id: int | str) -> list[dict[str, Any]]:
    pending = await get_group_pending_reminders(group_id)
    return [item for item in pending if item.get("creator_user_id") == str(user_id)]


async def mark_reminder_done(reminder_id: str) -> bool:
    return await _repo().update_status(reminder_id, "done", "done_at")


async def cancel_reminder(reminder_id: str, group_id: int | str, user_id: int | str) -> dict[str, Any] | None:
    return await _repo().cancel(reminder_id, group_id, user_id)


async def find_pending_reminder(reminder_id: str) -> dict[str, Any] | None:
    doc = await _repo().find_by_id(reminder_id)
    if doc and doc.get("status") == "pending":
        return doc
    return None


def _schedule_reminder_job(reminder_id: str, run_date: datetime) -> None:
    scheduler.add_job(
        _send_reminder,
        "date",
        run_date=run_date,
        args=[reminder_id],
        id=_job_id(reminder_id),
        replace_existing=True,
        misfire_grace_time=300,
    )


def _remove_reminder_job(reminder_id: str) -> None:
    try:
        scheduler.remove_job(_job_id(reminder_id))
    except Exception:
        pass


async def _send_reminder(reminder_id: str) -> None:
    reminder = await find_pending_reminder(reminder_id)
    if reminder is None:
        return

    raw_group_id = str(reminder.get("group_id", "")).strip()
    user_id = str(reminder.get("creator_user_id", "")).strip()
    if raw_group_id.isdigit() and not is_onebot_push_enabled():
        logger.info(
            "旧个人号群提醒已跳过并归档（仅保留官方机器人推送）: "
            f"reminder_id={reminder_id}, group_id={raw_group_id}"
        )
        await mark_reminder_done(reminder_id)
        return
    bot = select_bot_for_group(
        raw_group_id,
        preferred_bot_id=reminder.get("bot_id"),
        adapter_hint=reminder.get("adapter"),
    )
    if bot is None:
        logger.warning(f"机器人未就绪，提醒延后1分钟重试: reminder_id={reminder_id}, group_id={raw_group_id}")
        _schedule_reminder_job(reminder_id, datetime.fromtimestamp(time.time() + 60))
        return

    target_group_id = normalize_group_id_for_bot(bot, raw_group_id)
    message_text = reminder.get("message", "")
    mention_type = reminder.get("mention_type", "user")

    if mention_type == "all":
        message = build_bot_message(bot, text=f" {message_text}", at_all=True)
    else:
        message = build_bot_message(bot, text=f" {message_text}", user_id=user_id, at_user=True)

    try:
        await send_group_msg(bot, group_id=target_group_id, message=message)
        await mark_reminder_done(reminder_id)
        logger.info(
            "提醒发送成功: "
            f"group_id={raw_group_id}, user_id={user_id}, reminder_id={reminder_id}, mention_type={mention_type}"
        )
    except Exception as exc:
        logger.error(
            "提醒发送失败，1分钟后重试: "
            f"group_id={raw_group_id}, user_id={user_id}, reminder_id={reminder_id}, error={exc}"
        )
        _schedule_reminder_job(reminder_id, datetime.fromtimestamp(time.time() + 60))


def _build_list_message(reminders: list[dict[str, Any]]) -> str:
    lines = [f"当前群共有 {len(reminders)} 条待执行提醒："]
    for i, reminder in enumerate(reminders, 1):
        creator = str(reminder.get("creator_user_id", ""))
        creator_display = creator if creator.isdigit() else creator[:8]
        mention_label = "@all" if reminder.get("mention_type") == "all" else f"@{creator_display}"
        lines.append(
            f"{i}. [{_render_time(reminder.get('remind_at', ''))}] {mention_label} {reminder.get('message', '')}"
        )
    return "\n".join(lines)


async def _in_cancel_session(event: Event) -> bool:
    gid = get_group_id(event)
    uid = get_user_id(event)
    if not gid or not uid:
        return False

    key = _session_key(gid, uid)
    session = CANCEL_SESSIONS.get(key)
    if session is None:
        return False

    if time.time() > session["expires_at"]:
        CANCEL_SESSIONS.pop(key, None)
        return False

    return event.get_plaintext().strip().isdigit()


def register(
    reminder_matcher: Any,
    reminder_all_matcher: Any,
    reminder_list_matcher: Any,
    cancel_reminder_matcher: Any,
) -> None:
    # 使用捕获分组，确保 RegexGroup() 能取到用户输入的序号
    cancel_choice_matcher = on_regex(r"^\s*(\d+)\s*$", rule=Rule(_in_cancel_session), priority=4, block=True)
    logger.warning("提醒模块已注册: reminder/reminder_all/reminder_list/cancel_reminder")

    async def _handle_create(
        bot: Bot,
        event: Event,
        mention_type: str,
        matcher: Matcher,
        matched: tuple[str, ...],
    ) -> None:
        gid = get_group_id(event)
        uid = get_user_id(event)
        try:
            plain_text = event.get_plaintext().strip()
            logger.warning(
                f"收到提醒命令: event_type={event.get_type()}, mention_type={mention_type}, "
                f"matched={matched}, plain_text={plain_text!r}"
            )

            if not gid:
                logger.warning("提醒命令被拒绝: 非群消息")
                await matcher.finish("该命令仅支持群聊使用")
                return

            if len(matched) < 2:
                logger.error(f"提醒命令匹配参数异常: matched={matched}")
                await matcher.finish(
                    build_bot_message(bot, text=" 提醒参数解析失败，请重试", user_id=uid, at_user=True)
                )
                return

            remind_at = f"{matched[0].strip()}00"
            message_text = matched[1].strip()

            remind_at_dt = _parse_remind_at(remind_at)
            if remind_at_dt is None:
                logger.warning(f"提醒命令时间格式错误: remind_at={remind_at!r}")
                await matcher.finish(
                    build_bot_message(bot, text=" 时间格式错误，请使用 YYYYMMDDHHMM", user_id=uid, at_user=True)
                )
                return

            if remind_at_dt.timestamp() <= time.time():
                logger.warning(f"提醒命令时间过期: remind_at={remind_at!r}")
                await matcher.finish(
                    build_bot_message(bot, text=" 提醒时间必须晚于当前时间", user_id=uid, at_user=True)
                )
                return

            reminder = await create_reminder(
                group_id=gid,
                user_id=uid,
                remind_at=remind_at,
                message=message_text,
                mention_type=mention_type,
                bot_id=str(getattr(bot, "self_id", "") or "") or None,
                adapter=get_adapter_label(bot),
            )
            _schedule_reminder_job(reminder["reminder_id"], remind_at_dt)

            logger.info(
                "创建提醒成功: "
                f"group_id={gid}, user_id={uid}, reminder_id={reminder['reminder_id']}, "
                f"remind_at={remind_at}, mention_type={mention_type}"
            )
            await matcher.finish(
                build_bot_message(
                    bot,
                    text=f" 提醒已创建：{_render_time(remind_at)} {message_text}",
                    user_id=uid,
                    at_user=True,
                )
            )
        except FinishedException:
            raise
        except Exception as exc:
            logger.exception(f"处理提醒命令异常: mention_type={mention_type}, matched={matched}, error={exc}")
            if gid:
                await matcher.finish(
                    build_bot_message(bot, text=" 提醒处理失败，请稍后重试", user_id=uid, at_user=True)
                )
            else:
                await matcher.finish("提醒处理失败，请稍后重试")

    @reminder_matcher.handle()
    async def _handle_reminder(
        bot: Bot,
        event: Event,
        matcher: Matcher,
        matched: tuple = RegexGroup(),
    ) -> None:
        logger.warning(f"命中提醒 matcher: matched={matched}")
        await _handle_create(bot, event, "user", matcher, matched)

    @reminder_all_matcher.handle()
    async def _handle_reminder_all(
        bot: Bot,
        event: Event,
        matcher: Matcher,
        matched: tuple = RegexGroup(),
    ) -> None:
        logger.warning(f"命中提醒所有人 matcher: matched={matched}")
        await _handle_create(bot, event, "all", matcher, matched)

    @reminder_list_matcher.handle()
    async def _handle_reminder_list(event: Event, matcher: Matcher) -> None:
        gid = get_group_id(event)
        if not gid:
            await matcher.finish("该命令仅支持群聊使用")
            return

        reminders = await get_group_pending_reminders(gid)
        if not reminders:
            await matcher.finish("当前群没有待执行提醒")
            return

        await matcher.finish(_build_list_message(reminders))

    @cancel_reminder_matcher.handle()
    async def _handle_cancel_reminder(bot: Bot, event: Event, matcher: Matcher) -> None:
        gid = get_group_id(event)
        uid = get_user_id(event)
        if not gid:
            await matcher.finish("该命令仅支持群聊使用")
            return

        reminders = await get_user_pending_reminders(gid, uid)
        if not reminders:
            await matcher.finish(
                build_bot_message(bot, text=" 您当前没有可取消的提醒", user_id=uid, at_user=True)
            )
            return

        key = _session_key(gid, uid)
        CANCEL_SESSIONS[key] = {
            "group_id": gid,
            "user_id": uid,
            "reminder_ids": [item.get("reminder_id") or item.get("id") for item in reminders],
            "expires_at": time.time() + CANCEL_TIMEOUT_SECONDS,
        }

        lines = [f"{len(reminders)}条提醒可取消，请在{CANCEL_TIMEOUT_SECONDS}秒内回复序号："]
        for i, reminder in enumerate(reminders, 1):
            lines.append(f"{i}. [{_render_time(reminder['remind_at'])}] {reminder['message']}")
        await matcher.finish(
            build_bot_message(bot, text="\n" + "\n".join(lines), user_id=uid, at_user=True)
        )

    @cancel_choice_matcher.handle()
    async def _handle_cancel_choice(
        bot: Bot,
        event: Event,
        matcher: Matcher,
        matched: tuple = RegexGroup(),
    ) -> None:
        gid = get_group_id(event)
        uid = get_user_id(event)
        if not gid or not uid:
            return

        key = _session_key(gid, uid)
        session = CANCEL_SESSIONS.get(key)
        if session is None:
            return

        if time.time() > session["expires_at"]:
            CANCEL_SESSIONS.pop(key, None)
            await matcher.finish(
                build_bot_message(
                    bot,
                    text=" 取消提醒会话已超时，请重新输入“取消提醒”",
                    user_id=uid,
                    at_user=True,
                )
            )
            return

        if not matched:
            await matcher.finish(
                build_bot_message(bot, text=" 序号无效，请重新输入", user_id=uid, at_user=True)
            )
            return

        index = int(matched[0].strip())
        reminder_ids = session["reminder_ids"]
        if index <= 0 or index > len(reminder_ids):
            await matcher.finish(
                build_bot_message(bot, text=" 序号无效，请重新输入", user_id=uid, at_user=True)
            )
            return

        reminder_id = reminder_ids[index - 1]
        if not reminder_id:
            CANCEL_SESSIONS.pop(key, None)
            await matcher.finish(
                build_bot_message(bot, text=" 取消失败，提醒记录缺少有效 ID", user_id=uid, at_user=True)
            )
            return

        canceled = await cancel_reminder(reminder_id, gid, uid)
        if canceled is None:
            CANCEL_SESSIONS.pop(key, None)
            await matcher.finish(
                build_bot_message(
                    bot,
                    text=" 取消失败，提醒可能已执行或已被取消",
                    user_id=uid,
                    at_user=True,
                )
            )
            return

        _remove_reminder_job(reminder_id)
        CANCEL_SESSIONS.pop(key, None)

        logger.info(
            "取消提醒成功: "
            f"group_id={gid}, user_id={uid}, reminder_id={reminder_id}"
        )
        await matcher.finish(
            build_bot_message(
                bot,
                text=f" 已取消提醒：{_render_time(canceled['remind_at'])} {canceled['message']}",
                user_id=uid,
                at_user=True,
            )
        )
