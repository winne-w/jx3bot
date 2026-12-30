"""Private admin operations. Only IDs and non-secret state cross the chat boundary."""
import re
import time

from src.services.jx3 import jjc_pause

from src.infra.jjc_account_source import read_profile
from src.infra.jjc_profile_vault import open_profile, seal
from src.services.jx3.tuilan_account_service import _settings, read_health
from src.storage.mongo_repos.jjc_private_admin_repo import change, database, totals
from src.storage.mongo_repos.tuilan_account_repo import load_roster

ACTIONS = ("列表", "新增", "查看", "配置", "检查", "启用", "禁用", "统计") + jjc_pause.ACTIONS
LABELS = {"disabled": "已禁用", "legacy": "原有同步配置", "idle": "空闲",
          "expired": "授权过期", "online": "在线", "stale": "心跳过期",
          "unconfigured": "未配置", "forbidden": "上游拒绝", "rate_limited": "限流",
          "network_error": "网络异常", "manual_required": "需人工核验", "paused": "暂停"}
CONFLICT = "状态已变化，请重新查看账号后操作。"
ID = re.compile("[0-9]{2,32}")


def save_message(db, text, legacy=False):
    invalid = "格式错误，请私聊 /推栏账号配置 02 查看模板。每个字段只填一次，值不能为空。"
    lines = text.replace("\r\n", "\n").split("\n")
    if len(text) > 16384 or not 2 <= len(lines) <= 5 or not ID.fullmatch(lines[0].strip()):
        return invalid
    key = lines[0].strip()
    fields = {}
    for line in lines[1:]:
        if not line.isascii() or not line.isprintable():
            return invalid
        name, sep, value = line.partition("=")
        name = name.strip().lower()
        value = value.strip()
        if (not sep or not value or name not in ("ticket", "deviceid", "platform", "ua")
                or name in fields or value.startswith("<")):
            return invalid
        fields[name] = value
    if "ua" in fields:
        fields["user_agent"] = fields.pop("ua")
    if db is None:
        db = database()
    roster = load_roster(db)
    if legacy and key == "01" and not (roster or {}).get("independent"):
        return "01 使用原有配置，未修改。"
    if not roster or key not in _settings(roster):
        return f"请先发送 /推栏账号新增 {key}"
    if _settings(roster)[key]:
        return "请先禁用该账号再更新配置。"
    current = roster.get("profiles", {}).get(key, 0)
    version = max(current, roster.get("versions", {}).get(key, 0)) + 1
    try:
        previous = None
        if key in roster.get("sealed", {}):
            previous = open_profile(roster, key)
        elif current:
            try:
                source = read_profile(key)
            except ValueError:
                source = None
            if source and source.version == current:
                previous = {name: getattr(source, name) for name in
                            ("ticket", "deviceid", "platform", "user_agent")}
            elif len(fields) < 4:
                return "原配置不可用或版本不一致，请完整提交四项。"
        elif len(fields) < 4:
            return "首次配置请一次提交 ticket、deviceid、platform 和 ua 四项。"
        if previous is not None:
            fields = {**previous, **fields}
            if previous == fields:
                return f"推栏 {key} 配置未变化，版本 {current}。"
        blob = seal(roster, key, version, fields)
    except Exception:
        return "加密存储不可用，未修改配置。请联系运维检查密钥。"
    ok = change(db, roster, {"$inc": {"revision": 1},
                             "$set": {"profiles." + key: version, "sealed." + key: blob},
                             "$unset": {"verified." + key: "", "health." + key: ""}},
                {"accounts": {"$elemMatch": {"id": key, "enabled": False}}})
    if not ok:
        return CONFLICT
    if ("ticket" in fields and previous and fields["ticket"] != previous["ticket"]
            and roster.get("independent") and roster.get("resume", {}).get(key)):
        from src.services.jx3.jjc_account_runtime import check
        updated = load_roster(db)
        if updated["profiles"][key] == version and updated.get("resume", {}).get(key):
            return f"推栏 {key} 已保存。" + check(db, updated, key)
    return f"推栏 {key} 已保存，版本 {version}。授权未验证，账号仍禁用。"


def _profile_status(roster, key):
    version = roster.get("profiles", {}).get(key)
    if type(version) is not int or version < 1:
        return None, False
    try:
        if key in roster.get("sealed", {}):
            open_profile(roster, key)
            return version, roster.get("verified", {}).get(key) == version
        actual = read_profile(key)
    except ValueError:
        return None, False
    if actual.version != version:
        return None, False
    return version, roster.get("verified", {}).get(key) == version


def _summary(db, legacy, stats):
    view = read_health(db, legacy=legacy)
    rows = view["accounts"]
    if stats:
        waiting, active, recent = totals(db, time.time())
        lines = ["竞技同步统计", f"排队 {waiting} · 同步中 {active}",
                 f"近一小时更新角色 {recent} · 活跃 Worker {view['workers']}",
                 "全局" + ("未暂停" if view["global"] == "ready" else "暂停"),
                 "当前队列不记录账号归属，无分账号耗时数据。"]
    else:
        lines = [f"推栏账号 {len(rows)} 个 · 清单版本 {view['revision']}"]
    for row in rows:
        lines.append(row["account"] + "　" + LABELS.get(row["status"], "未知"))
    return "\n".join(lines)


def execute(db, action, key, legacy=False):
    if action in jjc_pause.ACTIONS:
        return jjc_pause.control(db if db is not None else database(), action, key)
    if action not in ACTIONS or (bool(key) if action in ("列表", "统计") else not ID.fullmatch(key)):
        return "请仅发送命令及所需数字编号，例如 /推栏账号查看 02。请勿发送凭据。"
    if db is None:
        db = database()
    if action in ("列表", "统计"):
        return _summary(db, legacy, action == "统计")
    roster = load_roster(db)
    if not roster:
        return "尚未初始化账号清单，暂不可操作。"
    entries = _settings(roster)
    if action == "新增":
        if key in entries:
            return "该账号已存在。"
        if key in roster.get("retired", []):
            return "该编号已退役，请更换编号。"
        ok = change(db, roster, {"$inc": {"revision": 1},
                                  "$push": {"accounts": {"id": key, "enabled": False}}})
        return f"已新增推栏 {key}，默认禁用。请发送 /推栏账号配置 {key}" if ok else CONFLICT
    if key not in entries:
        return "该账号不存在。"
    if key == "01" and legacy and not roster.get("independent"):
        return "01 使用原有单账号同步配置。此处不能改动旧消费者，授权有效性未知。"
    if action in ("查看", "检查"):
        if action == "检查" and roster.get("independent"):
            from src.services.jx3.jjc_account_runtime import check
            return f"推栏 {key} · " + check(db, roster, key)
        version, verified = _profile_status(roster, key)
        state = "清单已启用" if entries[key] else "已禁用"
        profile = f"配置完整，版本 {version}" if version else "未绑定有效配置"
        auth = "授权已验证" if verified else "授权未验证"
        health = roster.get("health", {}).get(key, {})
        detail = LABELS.get(health.get("status"), "")
        if health.get("status") == "auth_required":
            detail = "账号授权异常，请检查后重新启用。"
        if roster.get("resume", {}).get(key):
            detail = "授权暂停，换票验证后可恢复"
        if key in roster.get("holds", {}):
            detail += f" · 账号暂停 /推栏账号恢复 {key}"
        delivery = roster.get("delivery", {}).get(key, {})
        if delivery.get("sent") is False and delivery.get("version") == version:
            detail += " · 私聊告警发送失败"
        return f"推栏 {key} · {state}\n{profile} · {auth}" + ("\n" + detail if detail else "")
    if action == "配置":
        if entries[key]:
            return "请先禁用该账号再更新配置。"
        help_text = ("仅管理员私聊，QQ 或网关可能保留消息。首次一次发送五行，"
                     "后续只需命令行和要修改的字段，例如只保留下面前两行即可换票。\n"
                     f"/推栏账号配置 {key}\nticket=<凭据>\ndeviceid=<设备号>\n"
                     "platform=<平台>\nua=<客户端标识>")
        if key in roster.get("sealed", {}):
            return help_text
        try:
            profile = read_profile(key)
        except ValueError:
            return help_text
        current = roster.get("profiles", {}).get(key, 0)
        if profile.version == current:
            return f"推栏 {key} 已绑定版本 {current}，未重复修改。"
        if profile.version < current:
            return "配置版本过旧，请检查服务器配置。"
        ok = change(db, roster, {"$inc": {"revision": 1},
                                 "$set": {"profiles." + key: profile.version},
                                 "$unset": {"verified." + key: "", "health." + key: ""}})
        return (f"推栏 {key} 已绑定版本 {profile.version}，配置完整，授权未验证。"
                "账号仍为禁用状态。") if ok else CONFLICT
    enable = action == "启用"
    if not enable and roster.get("resume", {}).get(key):
        ok = change(db, roster, {"$inc": {"revision": 1}, "$unset": {
            "resume." + key: "", "verified." + key: "", "health." + key: ""}})
        return "已手动禁用，取消自动恢复。" if ok else CONFLICT
    if entries[key] == enable:
        return "清单已启用。" if enable else "已禁用。"
    conditions = {}
    if enable:
        version, verified = _profile_status(roster, key)
        if not verified:
            return "配置未验证，无法启用。"
        conditions = {"verified." + key: version, "profiles." + key: version}
    changes = {"$inc": {"revision": 1}, "$set": {"accounts.$.enabled": enable},
               "$unset": {"health." + key: ""}}
    if not enable:
        changes["$unset"]["verified." + key] = ""
    conditions["accounts"] = {"$elemMatch": {"id": key, "enabled": not enable}}
    if not change(db, roster, changes, conditions):
        return CONFLICT
    return "清单已启用，实际同步请核对 Worker 状态。" if enable else "已禁用，现有任务按租约收尾。"
