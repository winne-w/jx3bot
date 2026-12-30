"""Pause controls for independent JJC pools. All changes are scoped to a roster."""
import re
import time

from src.services.jx3.tuilan_account_service import _settings
from src.storage.mongo_repos.jjc_private_admin_repo import change
from src.storage.mongo_repos.tuilan_account_repo import load_roster

ACTIONS = ("Worker状态", "Worker暂停", "Worker恢复", "暂停", "恢复")


def diagnostic(data):
    def number(value):
        if type(value) in (str, int) and re.fullmatch(r"-?[0-9]{1,6}", str(value)):
            return int(value)
        return None
    http, code = number(data.get("_http", data.get("status_code"))), number(data.get("code"))
    source = "HTTP" if http and http >= 400 else "业务码" if code else "响应或网络"
    return {"http": http, "code": code, "source": source}


def blocked(doc, wid):
    _, _, key, slot = wid.split(":")
    holds = doc.get("holds", {})
    hold = holds.get(key + "_" + slot)
    return key in holds or bool(hold and ("until" not in hold or hold["until"] > time.time()))


def network_failure(db, doc, wid, info):
    _, _, key, slot = wid.split(":")
    name = key + "_" + slot
    version = doc["profiles"][key]
    old = doc.get("holds", {}).get(name)
    if old and "until" not in old:
        return
    count = old["count"] + 1 if old and old["version"] == version else 1
    now = time.time()
    event = dict(info, version=version, status="network_error", at=now, count=count)
    fields = {"holds." + name: event}
    if count < 3:
        event["until"] = now + (10 if count == 1 else 30)
    else:
        fields["pending." + name] = event
    db.tuilan_rosters.update_one(
        {"_id": "main", "verified." + key: version, "profiles." + key: version,
         "accounts": {"$elemMatch": {"id": key, "enabled": True}},
         "holds." + name: old}, {"$set": fields})


def describe(event):
    at = time.strftime("%m-%d %H:%M:%S", time.localtime(event.get("at", time.time())))
    if event["status"] == "manual":
        return at + " 手动暂停"
    return (f"{at} {event.get('source', '')} HTTP={event.get('http') or '-'} "
            f"业务码={event.get('code') if event.get('code') is not None else '-'}")


def status(db, doc):
    glob = db.jjc_sync_state.find_one({"key": "global"}) or {}
    lines = ["全局暂停 · 排查后 /jjc同步恢复" if glob.get("paused") else "全局未暂停"]
    holds = doc.get("holds", {})
    for key, enabled in _settings(doc).items():
        label = "启用" if enabled else "禁用"
        if key in holds:
            label += f" · 账号暂停 {describe(holds[key])} /推栏账号恢复 {key}"
        if doc.get("resume", {}).get(key):
            label += " · 授权过期，换票验证后恢复"
        last = doc.get("last_failure", {}).get(key)
        if last:
            label += f" · 上次异常 {last['status']} {describe(last)}"
        lines.append(f"{key} {label}")
        for i in range(4):
            hold = holds.get(f"{key}_{i}")
            if hold:
                reason = "网络异常" if hold["status"] == "network_error" else ""
                hint = (f"退避剩余 {max(0, int(hold['until'] - time.time()))} 秒"
                        if "until" in hold else f"已暂停 /推栏Worker恢复 {key} {i}")
                lines.append(f"  Worker {i} {reason} {describe(hold)} {hint}")
            else:
                lines.append(f"  Worker {i} 无单独暂停")
    return "\n".join(lines)


def control(db, action, args):
    doc = load_roster(db)
    if not doc or not doc.get("external") or not doc.get("independent"):
        return "未启用独立账号池。"
    if action == "Worker状态":
        return status(db, doc) if not args else "请发送 /推栏Worker状态"
    worker = action.startswith("Worker")
    if not re.fullmatch(r"[0-9]{2,32}" + (r"[ \t]+[0-3]" if worker else ""), args):
        return "请使用数字账号，Worker 编号为 0 至 3。"
    key = args.split()[0]
    if key not in _settings(doc):
        return "该账号不存在。"
    name = key + "_" + args[-1] if worker else key
    path = "holds." + name
    old = doc.get("holds", {}).get(name)
    pause = action.endswith("暂停")
    if not pause and not old:
        return "没有对应的独立暂停。授权异常请检查账号，恢复不会启用已禁用账号。"
    mutation = ({"$set": {path: {"status": "manual", "at": time.time()}}}
                if pause else {"$unset": {path: "", "pending." + name: ""}})
    if not worker and not pause:
        mutation["$unset"].pop("pending." + name)
    mutation["$inc"] = {"revision": 1}
    if not change(db, doc, mutation, {path: old}):
        return "状态已变化，请重新查询。"
    msg = ("Worker " if worker else "账号 ") + args + (" 已暂停。" if pause else " 已解除独立暂停。")
    doc = load_roster(db)
    if db.jjc_sync_state.find_one({"key": "global", "paused": True}):
        msg += "全局暂停仍生效。"
    if worker and key in doc.get("holds", {}):
        msg += "账号暂停仍生效。"
    if not _settings(doc).get(key):
        msg += "账号仍禁用。"
    return msg
