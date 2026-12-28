"""Small, synchronous monitor used from a separate process, never on the bot loop."""
import time


def read_inputs(db, accounts):
    now = time.time()
    state = db.jjc_sync_state.find_one({"key": "global"}, {"paused": 1, "reason": 1}) or {}
    docs = db.tuilan_accounts.find({"_id": {"$in": list(accounts)}},
                                   {"enabled": 1, "status": 1, "heartbeat": 1})
    workers = db.jjc_sync_workers.count_documents(
        {"mode": "full", "heartbeat_at": {"$gte": now - 120}, "status": {"$ne": "stopped"}},
        maxTimeMS=2000)
    return state, list(docs), workers, now


def update_agent(db, view, now, heartbeat):
    if heartbeat:
        db.tuilan_agent_health.update_one({"_id": "windows"},
            {"$set": {"heartbeat": now, "summary": view}}, upsert=True)
    agent = db.tuilan_agent_health.find_one({"_id": "windows"}, {"heartbeat": 1})
    return agent and agent.get("heartbeat", 0)
