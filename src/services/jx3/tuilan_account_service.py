"""Bounded account health projection. Never return upstream error text."""
import re

from src.storage.mongo_repos.tuilan_account_repo import read_inputs, update_agent

ACCOUNTS = ("01", "02")
STATES = {"online", "expired", "manual_required", "network_error", "forbidden",
          "rate_limited", "paused", "idle", "unknown"}


def classify(reason):
    text = str(reason).lower()
    if re.search(r"\b429\b|限流|too many requests", text):
        return "rate_limited"
    if re.search(r"\b403\b|forbidden|无权限|禁止访问", text):
        return "forbidden"
    if any(term in text for term in ("timeout", "超时", "proxyerror", "connecterror")):
        return "network_error"
    if any(term in text for term in ("ticket expired", "expired ticket", "登录过期",
                                     "登录失效", "ticket失效", "票据过期")):
        return "expired"
    if "鉴权" in text or "401" in text:
        return "manual_required"
    return "paused"


def snapshot(state, docs, workers, now, legacy=False):
    by_id = {d["_id"]: d for d in docs}
    rows = []
    for key in ACCOUNTS:
        doc = by_id.get(key)
        if not doc:
            status = "legacy" if legacy and key == "01" else "unconfigured"
        elif doc.get("enabled") is not True:
            status = "disabled"
        else:
            status = doc.get("status")
            if status not in STATES:
                status = "unknown"
            if status in ("online", "idle") and now - doc.get("heartbeat", 0) > 120:
                status = "stale"
        rows.append({"account": key, "status": status})
    return {"global": classify(state.get("reason")) if state.get("paused") else "ready",
            "workers": workers, "accounts": rows}


def report(collection, account, version, status, now):
    if account not in ACCOUNTS or status not in STATES or type(version) is not int or version < 1:
        raise ValueError("invalid health event")
    fields = {"status": status, "heartbeat": now}
    if status == "online":
        fields["last_success_at"] = now
    query = {"_id": account, "version": version, "enabled": True}
    if status in ("online", "idle"):
        query["status"] = {"$in": ["online", "idle", "network_error"]}
    return collection.update_one(query, {"$set": fields}).matched_count == 1


def read_health(db, heartbeat=False, legacy=False):
    state, docs, workers, now = read_inputs(db, ACCOUNTS)
    view = snapshot(state, docs, workers, now, legacy)
    last = update_agent(db, view, now, heartbeat)
    view["agent_online"] = bool(last and last >= now - 300)
    return view
