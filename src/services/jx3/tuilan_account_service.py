"""Bounded account health projection. Never return upstream error text."""
import re

from src.storage.mongo_repos.tuilan_account_repo import (
    load_roster, read_inputs, store_roster, update_agent,
)

LEGACY_IDS = ("01", "02")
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


def _entries(entries):
    if not isinstance(entries, list):
        raise ValueError("invalid list")
    result = {}
    for row in entries:
        if not isinstance(row, dict) or set(row) - {"id", "enabled"}:
            raise ValueError("invalid account fields")
        key = row.get("id")
        enabled = row.get("enabled", False)
        if (not isinstance(key, str) or not re.fullmatch("[0-9]{2,32}", key)
                or key in result or type(enabled) is not bool):
            raise ValueError("invalid account")
        result[key] = enabled
    return result


def _settings(roster):
    if roster is None:
        return dict.fromkeys(LEGACY_IDS, True)
    return _entries(roster["accounts"])


def apply_roster(db, data):
    """Validate the entire change before replacing one versioned document."""
    if not isinstance(data, dict) or set(data) != {"revision", "accounts"}:
        raise ValueError("invalid roster")
    accounts = _entries(data["accounts"])
    old = load_roster(db)
    previous = old["revision"] if old else 0
    if type(data["revision"]) is not int or data["revision"] != previous + 1:
        raise ValueError("stale revision")
    before = _settings(old)
    retired = set(old.get("retired", [])) if old else set()
    if retired.intersection(accounts):
        raise ValueError("retired account")
    if old:
        retired.update(before.keys() - accounts.keys())
    if any(enabled and key not in before for key, enabled in accounts.items()):
        raise ValueError("add new accounts disabled first")
    doc = {"_id": "main", "revision": previous + 1, "retired": sorted(retired),
           "accounts": [{"id": key, "enabled": enabled} for key, enabled in accounts.items()]}
    reset = [key for key in before if before[key] != accounts.get(key)]
    if not store_roster(db, doc, previous, reset):
        raise ValueError("concurrent update")
    return doc["revision"]


def snapshot(state, docs, workers, now, legacy=False, roster=None, allowed=None):
    by_id = {d["_id"]: d for d in docs}
    rows = []
    for key, enabled in _settings(roster).items():
        if allowed is not None and key not in allowed:
            continue
        doc = by_id.get(key)
        if not enabled:
            status = "disabled"
        elif not doc:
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


def report(collection, account, version, status, now, roster=None):
    if not _settings(roster).get(account) or status not in STATES or type(version) is not int or version < 1:
        raise ValueError("invalid health event")
    fields = {"status": status, "heartbeat": now}
    if status == "online":
        fields["last_success_at"] = now
    query = {"_id": account, "version": version, "enabled": True}
    if status in ("online", "idle"):
        query["status"] = {"$in": ["online", "idle", "network_error"]}
    if roster is not None:
        prefix = "health." + account + "."
        guard = {"_id": "main", "revision": roster["revision"],
                 "accounts": {"$elemMatch": {"id": account, "enabled": True}}}
        guard.update({prefix + k: v for k, v in query.items() if k != "_id"})
        change = {"$set": {prefix + k: v for k, v in fields.items()}}
        return collection.update_one(guard, change).matched_count == 1
    return collection.update_one(query, {"$set": fields}).matched_count == 1


def read_health(db, heartbeat=False, legacy=False, allowed=None):
    roster = load_roster(db)
    ids = [k for k in _settings(roster) if allowed is None or k in allowed]
    state, docs, workers, now = read_inputs(db, ids if roster is None else [])
    if roster is not None:
        health = roster.get("health", {})
        docs = [dict(health[key], _id=key) for key in ids if key in health]
    view = snapshot(state, docs, workers, now, legacy, roster, allowed)
    view["revision"] = roster["revision"] if roster else 0
    last = update_agent(db, view, now, heartbeat)
    view["agent_online"] = bool(last and last >= now - 300)
    return view
