from __future__ import annotations

import time
from typing import Any

import config as cfg
from nonebot import get_driver, logger, on_notice, on_regex
try:
    from nonebot.adapters import Bot, Event
except ImportError:  # pragma: no cover
    Bot = Any  # type: ignore[assignment,misc]
    Event = Any  # type: ignore[assignment,misc]
from nonebot.rule import Rule

from src.infra.qq_compat import get_user_id

from src.plugins.jx3bot_handlers.announcements import register as register_announcements
from src.plugins.jx3bot_handlers.baizhan import register as register_baizhan
from src.plugins.jx3bot_handlers.cache_init import register as register_cache_init
from src.plugins.jx3bot_handlers.exam import register as register_exam
from src.plugins.jx3bot_handlers.fraud import register as register_fraud
from src.plugins.jx3bot_handlers.help import register as register_help
from src.plugins.jx3bot_handlers.jjc_match_data_sync import register as register_jjc_match_data_sync
from src.plugins.jx3bot_handlers.jjc_ranking import register as register_jjc_ranking
from src.plugins.jx3bot_handlers.lifecycle import register as register_lifecycle
from src.plugins.jx3bot_handlers.mingpian import register as register_mingpian
from src.plugins.jx3bot_handlers.queries import register as register_queries
from src.plugins.jx3bot_handlers.reminder import register as register_reminder
from src.plugins.jx3bot_handlers.trade import register as register_trade
from src.plugins.jx3bot_handlers.usage_guide import register as register_usage_guide
from src.plugins.jx3bot_handlers.zili import register as register_zili
from src.renderers.jx3.image import render_template_image
from src.renderers.jx3.jjc_ranking import send_combined_ranking_image, send_split_ranking_images
from src.services.jx3.singletons import (
    env,
    group_config_repo,
    jjc_match_data_sync_service,
    jjc_ranking_service,
)
from src.services.jx3.baizhan_skill_icons import ensure_baizhan_skill_icons
from src.utils.defget import download_json, fetch_json, get
from src.utils.shared_data import user_sessions
from src.utils.time_format import format_time_duration

MAX_DEPTH = 2  # 0是顶层，1是第一层子项目，2是第二层子项目，最多显示3层

driver = get_driver()

SERVER_DATA_FILE = "server_data.json"
GROUP_CONFIG_FILE = "groups.json"


def _set_server_data_cache(value: Any) -> None:
    if hasattr(driver, "state"):
        driver.state.jx3_server_data_cache = value
    else:
        setattr(driver, "jx3_server_data_cache", value)


def _set_token_data(value: Any) -> None:
    if hasattr(driver, "state"):
        driver.state.jx3_token_data = value
    else:
        setattr(driver, "jx3_token_data", value)


register_cache_init(
    driver,
    download_json=download_json,
    jiaoyiget=fetch_json,
    token=cfg.TOKEN,
    server_data_file=SERVER_DATA_FILE,
    set_server_data_cache=_set_server_data_cache,
    set_token_data=_set_token_data,
    ensure_baizhan_skill_icons=ensure_baizhan_skill_icons,
)


yanhua = on_regex(cfg.REGEX_PATTERNS["烟花查询"])
qiyu = on_regex(cfg.REGEX_PATTERNS["奇遇查询"])
zhuangfen = on_regex(cfg.REGEX_PATTERNS["装备查询"])
online = on_regex(cfg.REGEX_PATTERNS["在线查询"])
jjc = on_regex(cfg.REGEX_PATTERNS["竞技查询"])
fuben = on_regex(cfg.REGEX_PATTERNS["副本查询"])
jiayi = on_regex(cfg.REGEX_PATTERNS["交易行查询"])
pianzi = on_regex(cfg.REGEX_PATTERNS["骗子查询"])
keju = on_regex(cfg.REGEX_PATTERNS["科举答题"])
jigai = on_regex(cfg.REGEX_PATTERNS["技改"])
gengxin = on_regex(cfg.REGEX_PATTERNS["更新"])
huodong = on_regex(cfg.REGEX_PATTERNS["活动"])
mingpian = on_regex(cfg.REGEX_PATTERNS["名片查询"])
baizhan = on_regex(cfg.REGEX_PATTERNS["百战查询"])
zili = on_regex(cfg.REGEX_PATTERNS["资历查询"])


async def _in_zili_session(event: Event) -> bool:
    user_id = get_user_id(event)
    if not user_id:
        return False
    session = user_sessions.get(user_id)
    if not session:
        return False
    expiry_time = session.get("expiry_time", 0)
    if time.time() > expiry_time:
        user_sessions.pop(user_id, None)
        return False
    return True


zili_choice = on_regex(cfg.REGEX_PATTERNS["资历选择"], rule=Rule(_in_zili_session))
zhanji_ranking = on_regex(cfg.REGEX_PATTERNS["竞技排名"])
jjc_sync_admin = on_regex(r"^\s*/jjc同步.*")
reminder = on_regex(cfg.REGEX_PATTERNS["提醒"], priority=5, block=True)
reminder_all = on_regex(cfg.REGEX_PATTERNS["提醒所有人"], priority=5, block=True)
reminder_list = on_regex(cfg.REGEX_PATTERNS["提醒列表"], priority=5, block=True)
cancel_reminder = on_regex(cfg.REGEX_PATTERNS["取消提醒"], priority=5, block=True)

BOT_STATUS = {
    "startup_time": 0,
    "last_offline_time": 0,
    "offline_duration": 0,
    "connection_count": 0,
    "last_connect_time": 0,
    "status_file": "log.txt",
}

register_lifecycle(driver, BOT_STATUS)

register_announcements(
    huodong,
    gengxin,
    jigai,
    jiaoyiget=fetch_json,
    skill_records_url=cfg.SKILL_records_URL,
)

help_cmd = on_regex(r"^\s*/?帮助", priority=5)
register_help(
    help_cmd,
    env,
    group_config_file=GROUP_CONFIG_FILE,
    bot_status=BOT_STATUS,
    load_groups=group_config_repo.load,
    format_time_duration=format_time_duration,
)

usage_guide_cmd = on_regex(
    cfg.REGEX_PATTERNS.get("使用说明", r"^\s*/?(?:使用说明|权限说明|设置说明)\s*$"),
    priority=5,
    block=True,
)
register_usage_guide(usage_guide_cmd)

register_exam(keju, jiaoyiget=fetch_json)
register_fraud(pianzi, get=get, token=cfg.TOKEN)
register_baizhan(baizhan, env)

register_queries(
    env=env,
    yanhua_matcher=yanhua,
    qiyu_matcher=qiyu,
    zhuangfen_matcher=zhuangfen,
    online_matcher=online,
    jjc_matcher=jjc,
    fuben_matcher=fuben,
)

register_mingpian(mingpian)
register_trade(jiayi, env)
register_zili(zili, zili_choice, env, max_depth=MAX_DEPTH)
register_reminder(reminder, reminder_all, reminder_list, cancel_reminder)

register_jjc_ranking(
    zhanji_ranking,
    query_jjc_ranking=jjc_ranking_service.query_jjc_ranking,
    calculate_season_week_info=jjc_ranking_service.calculate_season_week_info,
    get_ranking_kungfu_data=jjc_ranking_service.get_ranking_kungfu_data,
    save_ranking_stats=jjc_ranking_service.save_ranking_stats,
    generate_split_ranking_images=lambda bot, event, stats, week_info, show_legendary: send_split_ranking_images(
        bot,
        event,
        env=env,
        render_template_image=render_template_image,
        current_season=cfg.CURRENT_SEASON,
        stats=stats,
        week_info=week_info,
        show_legendary=show_legendary,
    ),
    generate_combined_ranking_image=lambda bot, event, stats, week_info, show_legendary: send_combined_ranking_image(
        bot,
        event,
        env=env,
        render_template_image=render_template_image,
        current_season=cfg.CURRENT_SEASON,
        stats=stats,
        week_info=week_info,
        show_legendary=show_legendary,
    ),
)

register_jjc_match_data_sync(
    jjc_sync_admin,
    sync_service=jjc_match_data_sync_service,
    admin_qq=cfg.ADMIN_QQ,
)

try:
    from nonebot.adapters.qq.event import GroupAddRobotEvent, GroupDelRobotEvent

    qq_group_robot_notice = on_notice(priority=10, block=False)

    @qq_group_robot_notice.handle()
    async def _handle_qq_group_robot_notice(bot: Bot, event: Event) -> None:
        if isinstance(event, GroupAddRobotEvent):
            logger.info(
                "QQ官方机器人入群事件: group_openid={} op_member_openid={}",
                getattr(event, "group_openid", ""),
                getattr(event, "op_member_openid", ""),
            )
            try:
                await bot.send(
                    event,
                    "大家好，我是剑网3查询助手「一十七」！\n"
                    "👉 请本群【群主】发送「@一十七 /使用说明」，按图文指引开启「获取群内全部消息」与「机器人主动在群聊内发言」权限；\n"
                    "开启后即可免 @ 直接发送查询指令，并由管理员发送「/绑定 服务器名」启用本群功能！",
                )
            except Exception as exc:
                logger.warning("入群引导消息发送失败: {}", exc)
        elif isinstance(event, GroupDelRobotEvent):
            logger.info(
                "QQ官方机器人退群事件: group_openid={} op_member_openid={}",
                getattr(event, "group_openid", ""),
                getattr(event, "op_member_openid", ""),
            )
except ImportError:  # pragma: no cover
    pass
