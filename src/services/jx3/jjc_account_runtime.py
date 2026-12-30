"""Versioned JJC account sessions. No raw upstream failures leave this module."""
import asyncio
import re
import uuid
import time
from urllib.parse import urlsplit

import httpx
from nonebot import logger

from src.services.jx3.jjc_pause import blocked, describe, diagnostic, network_failure

from src.infra.jjc_profile_vault import open_profile, seal
from src.services.jx3.tuilan_account_service import _settings, classify
from src.storage.mongo_repos.jjc_private_admin_repo import change, database
from src.storage.mongo_repos.tuilan_account_repo import load_roster
from src.utils.tuilan_request import account_request, build_tuilan_request

HISTORY = "https://m.pvp.xoyo.com/3c/mine/match/history"
LABELS = {"expired": "授权过期", "auth_required": "账号授权异常",
          "forbidden": "访问被拒绝", "rate_limited": "请求受限",
          "network_error": "网络或响应异常", "manual_required": "需要人工检查",
          "paused": "全局暂停中", "changed": "配置已变化", "online": "授权已验证"}


_ENDPOINTS = {
    "/3c/mine/match/history", "/3c/mine/match/detail", "/3c/mine/match/replay",
    "/mine/match/person-history", "/role/indicator",
}


class _Response(dict):
    """Keep transport facts separate from upstream JSON and credentials."""

    def __init__(self, body, http, kind):
        super().__init__(body)
        self.http = http
        self.kind = kind


def _diagnose(data, url, started, account, worker, reason):
    info = diagnostic(data)
    path = urlsplit(url).path
    endpoint = path if path in _ENDPOINTS else "other"
    elapsed = int((time.monotonic() - started) * 1000)
    if isinstance(data, _Response):
        info["http"] = data.http
        kind = data.kind
    else:
        kind = "Unknown"
    info.update(kind=kind, endpoint=endpoint, elapsed_ms=elapsed, worker=worker)
    logger.warning(
        f"JJC 推栏请求异常 account={account} worker={worker} endpoint={endpoint} "
        f"elapsed_ms={elapsed} http={info['http'] or '-'} code={info['code']} "
        f"kind={kind} reason={reason}"
    )
    return info


def request(profile, url, params):
    target = urlsplit(url)
    if (target.scheme, target.netloc) != ("https", "m.pvp.xoyo.com"):
        return _Response({"error": "forbidden"}, None, "RejectedTarget")
    headers, raw = build_tuilan_request(params, profile=profile)
    try:
        with httpx.Client(verify=True, timeout=20, headers=headers, follow_redirects=False) as client:
            response = client.post(url, content=raw.encode("utf-8"))
            status = response.status_code
            try:
                result = response.json()
            except ValueError:
                result, kind = {}, "InvalidJSON"
            else:
                if not isinstance(result, dict):
                    result, kind = {}, "UnexpectedJSON"
                else:
                    kind = "Business" if result else "EmptyObject"
            if status != 200:
                result.update(status_code=status, error="http_failure")
                kind = "HTTPStatus"
            if result:
                result["_http"] = status
            return _Response(result or {"error": "network_error"}, status, kind)
    except (httpx.HTTPError, OSError, ValueError) as exc:
        kind = next((cls.__name__ for cls in type(exc).__mro__
                     if cls.__module__ in ("httpx", "httpx._exceptions", "builtins")), "TransportError")
        return _Response({"error": "network_error"}, None, kind)


def failure(data):
    codes = (str(data.get("status_code")), str(data.get("code")))
    text = " ".join(str(data.get(k, "")) for k in ("error", "message", "msg")).lower()
    status = classify(text)
    if "429" in codes or status == "rate_limited" or "频繁" in text:
        return "rate_limited"
    if "403" in codes or status == "forbidden":
        return "forbidden"
    if status == "expired" or any(
            k in text for k in ("token expired", "token过期", "登录已过期", "请重新登录")):
        return "expired"
    if "401" in codes:
        return "manual_required"
    if "network_error" in text or status == "network_error" or data.get("status_code"):
        return "network_error"
    if "-700" in codes or any(k in text for k in ("token", "ticket", "登录", "鉴权", "未授权")):
        return "manual_required"
    return None


def accepted(data):
    return bool(isinstance(data, dict) and not data.get("error") and not failure(data)
                and type(data.get("code")) is int and data["code"] == 0
                and isinstance(data.get("data"), list) and data["data"]
                and isinstance(data["data"][0], dict)
                and str(data["data"][0].get("match_id", "")).isdigit())


def category(data):
    status = failure(data)
    if status == "manual_required" and str(data.get("status_code")) == "401":
        return "auth_required"
    return status


def probe(db, profile, info=None, key="01"):
    role = db.jjc_sync_identity_queue.find_one(
        {"global_role_id": {"$regex": "^SK01-"}, "last_synced_at": {"$gt": 0}},
        {"global_role_id": 1}, max_time_ms=4000)
    if not role:
        return "manual_required"
    started = time.monotonic()
    data = request(profile, HISTORY, {"global_role_id": role["global_role_id"], "size": 1, "cursor": 0})
    if accepted(data):
        return "online"
    reason = category(data) or "manual_required"
    facts = _diagnose(data, HISTORY, started, key, "probe", reason)
    if info is not None:
        info.update(facts)
    return reason


def initial_profile():
    headers, _ = build_tuilan_request()
    return {"ticket": headers["token"], "deviceid": headers["deviceid"],
            "platform": headers["platform"], "user_agent": headers["User-Agent"]}


def migrate(db):
    doc = load_roster(db)
    if doc.get("independent"):
        return "already"
    if not _settings(doc).get("01") or any("01" in doc.get(k, {}) for k in ("profiles", "sealed")):
        return "changed"
    profile = initial_profile()
    if not all(profile.values()):
        return "manual_required"
    status = probe(db, profile)
    if status != "online":
        return status
    version = doc.get("versions", {}).get("01", 0) + 1
    blob = seal(doc, "01", version, profile)
    if not change(db, doc, {"$inc": {"revision": 1}, "$set": {
            "profiles.01": version, "verified.01": version, "sealed.01": blob,
            "independent": True}}, {"independent": {"$ne": True}, "profiles.01": {"$exists": False}}):
        return "changed"
    return "online"


def eligible(doc):
    return [k for k, enabled in _settings(doc).items() if enabled and k in doc.get("sealed", {})
            and k not in doc.get("holds", {}) and doc.get("profiles", {}).get(k) and
            doc["profiles"][k] == doc.get("verified", {}).get(k)]


def record_failure(db, doc, key, status, info=None):
    version = doc["profiles"][key]
    event = dict(info or {}, version=version, status=status, at=time.time())
    global_stop = status in ("forbidden", "rate_limited", "manual_required")
    if global_stop:
        if not db.tuilan_rosters.find_one({"_id": "main", "profiles." + key: version}, {"_id": 1}):
            return
        state = db.jjc_sync_state
        state.update_one({"key": "global"}, {"$setOnInsert": {"paused": False}}, upsert=True)
        changed = state.update_one({"key": "global", "paused": False}, {"$set": {
            "paused": True, "reason": "推栏 " + key + " " + status, "updated_at": time.time()}})
    match = {"_id": "main", "profiles." + key: version,
             "accounts": {"$elemMatch": {"id": key, "enabled": True}}}
    fields = {"health." + key: {"version": version, "heartbeat": time.time(),
                                "status": status, "enabled": True}}
    fields["last_failure." + key] = event
    update = {"$set": fields}
    if status in ("expired", "auth_required"):
        match["verified." + key] = version
        fields["accounts.$.enabled"] = False
        if status == "expired":
            fields["resume." + key] = True
        update["$inc"] = {"revision": 1}
        update["$unset"] = {"verified." + key: ""}
    matched = db.tuilan_rosters.update_one(match, update).matched_count
    if global_stop:
        if not changed.modified_count:
            return
        db.tuilan_rosters.update_one(
            {"_id": "main", "profiles." + key: version},
            {"$set": {"last_failure." + key: event, "pending." + key: event}})
    elif matched:
        db.tuilan_rosters.update_one(
            {"_id": "main", "profiles." + key: version,
             "alerted." + key + "." + status: {"$ne": version}},
            {"$set": {"alerted." + key + "." + status: version,
                      "pending." + key: event}})


def slots(key):
    if not re.fullmatch("[0-9]{2,32}", key):
        raise ValueError("invalid account")
    return [f"bot:pool:{key}:{i}" for i in range(4)]


def remote_probe(db, key, version, info=None):
    nonce = uuid.uuid4().hex
    jobs = db.jjc_account_checks
    jobs.replace_one({"_id": key}, {"_id": key, "nonce": nonce, "version": version,
                     "until": time.time()+45, "state": "waiting"}, upsert=True)
    for _ in range(100):
        time.sleep(.5)
        job = jobs.find_one({"_id": key, "nonce": nonce})
        if not job:
            return "changed"
        if job["state"] == "done":
            if info is not None:
                info.update(job.get("diagnostic", {}))
            return job["result"]
    return "network_error"


def process_probe(db, key):
    jobs = db.jjc_account_checks
    job = jobs.find_one_and_update({"_id": key, "state": "waiting", "until": {"$gt": time.time()}},
                                   {"$set": {"state": "running"}})
    if not job:
        return
    doc = load_roster(db)
    status = "changed"
    info = {}
    if db.jjc_sync_state.find_one({"key": "global", "paused": True}):
        status = "paused"
    elif (doc and doc.get("external") and key in _settings(doc)
          and doc.get("profiles", {}).get(key) == job["version"]):
        try:
            status = probe(db, open_profile(doc, key), info, key)
        except ValueError:
            status = "manual_required"
    jobs.update_one({"_id": key, "nonce": job["nonce"]},
                    {"$set": {"state": "done", "result": status, "diagnostic": info}})


def check(db, doc, key):
    if db.jjc_sync_state.find_one({"key": "global", "paused": True}):
        return LABELS["paused"]
    version = doc.get("profiles", {}).get(key)
    if not version or key not in doc.get("sealed", {}):
        return "请先通过私聊保存完整配置。"
    info = {}
    try:
        status = (remote_probe(db, key, version, info) if doc.get("external")
                  else probe(db, open_profile(doc, key), info, key))
    except ValueError:
        return "配置不可读，请检查密钥。"
    if status in ("paused", "changed"):
        return LABELS[status]
    if status != "online":
        record_failure(db, doc, key, status, info)
        if not _settings(doc)[key]:
            change(db, doc, {"$inc": {"revision": 1}, "$unset": {"verified." + key: ""}})
        return LABELS[status] + "，未通过本次检查。"
    resume = bool(doc.get("resume", {}).get(key))
    fields = {"verified." + key: version}
    if resume:
        fields["accounts.$.enabled"] = True
    if not change(db, doc, {"$set": fields, "$inc": {"revision": 1},
                            "$unset": {"resume." + key: ""}},
                  {"profiles." + key: version, "accounts": {"$elemMatch": {"id": key}}}):
        return LABELS["changed"]
    return f"授权已验证，版本 {version}。" + ("已恢复同步。" if resume else
                                      "已启用。" if _settings(doc)[key] else "仍禁用，可执行启用。")


class Session:
    def __init__(self, db, doc, key, wid=None):
        self.wid = wid
        self.db, self.doc, self.key = db, doc, key
        self.profile = open_profile(doc, key)
        self.version = doc["profiles"][key]
        self.stop = None
        self.requests = 0

    def __call__(self, url, params):
        if not self.stop:
            current = load_roster(self.db)
            if (not current.get("independent") or self.key not in eligible(current)
                    or (self.wid and blocked(current, self.wid))
                    or current["profiles"][self.key] != self.version
                    or self.db.jjc_sync_state.find_one({"key": "global", "paused": True})):
                self.stop = "changed"
        if not self.stop:
            started = time.monotonic()
            result = request(self.profile, url, params)
            self.stop = category(result)
            if not self.stop:
                self.requests += 1
                if self.wid:
                    name = self.key + "_" + self.wid.split(":")[-1]
                    old = current.get("holds", {}).get(name)
                    if old and "until" in old:
                        self.db.tuilan_rosters.update_one(
                            {"_id": "main", "holds." + name: old, "profiles." + self.key: self.version},
                            {"$unset": {"holds." + name: ""}})
                return result
            info = _diagnose(result, url, started, self.key, self.wid or "shared", self.stop)
            if self.wid and self.stop == "network_error":
                network_failure(self.db, current, self.wid, info)
            else:
                record_failure(self.db, self.doc, self.key, self.stop, info)
        return {"error": "sync interrupted: " + self.stop}

    def heartbeat(self, outcome):
        if self.stop or outcome.get("paused"):
            return
        key, version = self.key, self.version
        update = {"$set": {"health." + key: {"version": version, "enabled": True,
                  "status": "online" if self.requests else "idle", "heartbeat": time.time()}}}
        if self.requests:
            update["$inc"] = {"requests." + key: self.requests}
        self.db.tuilan_rosters.update_one({"_id": "main", "verified." + key: version,
            "accounts": {"$elemMatch": {"id": key, "enabled": True}}}, update)


async def send_alert(message):
    from src.plugins.status_monitor import _send_admin_qq_alert
    return await _send_admin_qq_alert(message)


async def notify(db, doc):
    for key, event in doc.get("pending", {}).items():
        if not await asyncio.to_thread(db.tuilan_rosters.find_one_and_update,
                {"_id": "main", "pending." + key: event},
                {"$unset": {"pending." + key: ""}}, projection={"_id": 1}):
            continue
        try:
            reason = event["status"]
            if "_" in key:
                account, slot = key.split("_")
                hint = f"单槽暂停，检查网络后 /推栏Worker恢复 {account} {slot}"
            elif reason in ("expired", "auth_required"):
                hint = f"账号四槽已停，请私聊 /推栏账号查看 {key} 并重新验证"
            elif reason == "network_error":
                hint = f"请检查网络和 /推栏账号查看 {key}"
            else:
                hint = "全局暂停，确认上游恢复后 /jjc同步恢复"
            message = f"推栏 {key} · 版本 {event['version']} · {LABELS[reason]} {describe(event)}。{hint}"
            sent = await send_alert(message)
        except Exception:
            sent = False
        await asyncio.to_thread(db.tuilan_rosters.update_one, {"_id": "main"},
            {"$set": {"delivery." + key: dict(event, sent=sent)}})


async def dispatch(tick, *, mode, worker_id):
    db = await asyncio.to_thread(database)
    doc = await asyncio.to_thread(load_roster, db)
    owned = worker_id.startswith("bot:pool:")
    if not doc or owned != bool(doc.get("external")):
        if owned:
            raise asyncio.CancelledError()
        return {"idle": True}
    if owned:
        key = worker_id.split(":")[2]
        if (not doc.get("independent") or key not in eligible(doc)
                or worker_id not in slots(key) or blocked(doc, worker_id)):
            raise asyncio.CancelledError()
    if not doc.get("independent"):
        return await tick(mode=mode, worker_id=worker_id)
    if not owned:
        await notify(db, doc)
        keys = eligible(doc)
        if not keys:
            return {"idle": True}
        key = keys[int(worker_id.rsplit(":", 1)[1]) % len(keys)]
    try:
        session = await asyncio.to_thread(Session, db, doc, key, worker_id if owned else None)
    except ValueError:
        await asyncio.to_thread(record_failure, db, doc, key, "manual_required")
        return {"idle": True}
    token = account_request.set(session)
    try:
        result = await tick(mode=mode, worker_id=worker_id)
    finally:
        account_request.reset(token)
    await asyncio.to_thread(session.heartbeat, result)
    return result
