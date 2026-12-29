"""Versioned JJC account sessions. No raw upstream failures leave this module."""
import asyncio
import re
import uuid
import time
from urllib.parse import urlsplit

import httpx

from src.infra.jjc_profile_vault import open_profile, seal
from src.services.jx3.tuilan_account_service import _settings, classify
from src.storage.mongo_repos.jjc_private_admin_repo import change, database
from src.storage.mongo_repos.tuilan_account_repo import load_roster
from src.utils.tuilan_request import account_request, build_tuilan_request

HISTORY = "https://m.pvp.xoyo.com/3c/mine/match/history"
LABELS = {"expired": "授权过期", "forbidden": "访问被拒绝", "rate_limited": "请求受限",
          "network_error": "网络或响应异常", "manual_required": "需要人工检查",
          "paused": "全局暂停中", "changed": "配置已变化", "online": "授权已验证"}


def request(profile, url, params):
    target = urlsplit(url)
    if (target.scheme, target.netloc) != ("https", "m.pvp.xoyo.com"):
        return {"error": "forbidden"}
    headers, raw = build_tuilan_request(params, profile=profile)
    try:
        with httpx.Client(verify=True, timeout=20, headers=headers, follow_redirects=False) as client:
            response = client.post(url, content=raw.encode("utf-8"))
            try:
                result = response.json()
            except ValueError:
                result = {}
            if not isinstance(result, dict):
                result = {}
            if response.status_code != 200:
                result["status_code"] = response.status_code
                result["error"] = "http_failure"
            return result or {"error": "network_error"}
    except (httpx.HTTPError, OSError, ValueError):
        return {"error": "network_error"}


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


def probe(db, profile):
    role = db.jjc_sync_identity_queue.find_one(
        {"global_role_id": {"$regex": "^SK01-"}, "last_synced_at": {"$gt": 0}},
        {"global_role_id": 1}, max_time_ms=4000)
    if not role:
        return "manual_required"
    data = request(profile, HISTORY, {"global_role_id": role["global_role_id"], "size": 1, "cursor": 0})
    return "online" if accepted(data) else failure(data) or "manual_required"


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
            and doc.get("profiles", {}).get(k) and
            doc["profiles"][k] == doc.get("verified", {}).get(k)]


def record_failure(db, doc, key, status):
    version = doc["profiles"][key]
    if status in ("forbidden", "rate_limited", "manual_required"):
        state = db.jjc_sync_state
        state.update_one({"key": "global"}, {"$setOnInsert": {"paused": False}}, upsert=True)
        state.update_one({"key": "global", "paused": False}, {"$set": {
            "paused": True, "reason": "推栏 " + key + " " + status, "updated_at": time.time()}})
    match = {"_id": "main", "profiles." + key: version,
             "accounts": {"$elemMatch": {"id": key, "enabled": True}}}
    fields = {"health." + key: {"version": version, "heartbeat": time.time(),
                                "status": status, "enabled": True}}
    update = {"$set": fields}
    if status == "expired":
        match["verified." + key] = version
        fields.update({"accounts.$.enabled": False, "resume." + key: True})
        update["$inc"] = {"revision": 1}
        update["$unset"] = {"verified." + key: ""}
    if db.tuilan_rosters.update_one(match, update).matched_count:
        db.tuilan_rosters.update_one(
            {"_id": "main", "profiles." + key: version,
             "alerted." + key + "." + status: {"$ne": version}},
            {"$set": {"alerted." + key + "." + status: version,
                      "pending." + key: {"version": version, "status": status}}})


def slots(key):
    if not re.fullmatch("[0-9]{2,32}", key):
        raise ValueError("invalid account")
    return [f"bot:pool:{key}:{i}" for i in range(4)]


def remote_probe(db, key, version):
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
    if db.jjc_sync_state.find_one({"key": "global", "paused": True}):
        status = "paused"
    elif (doc and doc.get("external") and key in _settings(doc)
          and doc.get("profiles", {}).get(key) == job["version"]):
        try:
            status = probe(db, open_profile(doc, key))
        except ValueError:
            status = "manual_required"
    jobs.update_one({"_id": key, "nonce": job["nonce"]},
                    {"$set": {"state": "done", "result": status}})


def check(db, doc, key):
    if db.jjc_sync_state.find_one({"key": "global", "paused": True}):
        return LABELS["paused"]
    version = doc.get("profiles", {}).get(key)
    if not version or key not in doc.get("sealed", {}):
        return "请先通过私聊保存完整配置。"
    try:
        status = (remote_probe(db, key, version) if doc.get("external")
                  else probe(db, open_profile(doc, key)))
    except ValueError:
        return "配置不可读，请检查密钥。"
    if status in ("paused", "changed"):
        return LABELS[status]
    if status != "online":
        record_failure(db, doc, key, status)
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
    def __init__(self, db, doc, key):
        self.db, self.doc, self.key = db, doc, key
        self.profile = open_profile(doc, key)
        self.version = doc["profiles"][key]
        self.stop = None
        self.requests = 0

    def __call__(self, url, params):
        if not self.stop:
            current = load_roster(self.db)
            if (not current.get("independent") or self.key not in eligible(current)
                    or current["profiles"][self.key] != self.version
                    or self.db.jjc_sync_state.find_one({"key": "global", "paused": True})):
                self.stop = "changed"
        if not self.stop:
            result = request(self.profile, url, params)
            self.stop = failure(result)
            if not self.stop:
                self.requests += 1
                return result
            record_failure(self.db, self.doc, self.key, self.stop)
        return {"error": "auth interrupted: " + self.stop, "code": 401}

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
            message = f"推栏 {key} · 版本 {event['version']} · {LABELS[event['status']]}。请私聊 /推栏账号查看 {key}"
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
        if not doc.get("independent") or key not in eligible(doc) or worker_id not in slots(key):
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
        session = await asyncio.to_thread(Session, db, doc, key)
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
