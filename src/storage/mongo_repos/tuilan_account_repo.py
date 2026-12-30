"""Small, synchronous monitor used from a separate process, never on the bot loop."""
import time


def load_roster(db):
    return db.tuilan_rosters.find_one({"_id": "main"})


def store_roster(db, doc, previous, reset):
    from pymongo.errors import DuplicateKeyError
    try:
        change = {"$set": {k: v for k, v in doc.items() if k != "_id"}}
        if reset:
            change["$unset"] = {"health." + key: "" for key in reset}
        result = db.tuilan_rosters.update_one(
            {"_id": "main", "revision": previous}, change, upsert=previous == 0)
    except DuplicateKeyError:
        return False
    return result.matched_count == 1 or (previous == 0 and result.upserted_id is not None)


def read_inputs(db, accounts):
    now = time.time()
    state = db.jjc_sync_state.find_one({"key": "global"}, {"paused": 1, "reason": 1}) or {}
    docs = db.tuilan_accounts.find({"_id": {"$in": list(accounts)}},
                                   {"enabled": 1, "status": 1, "heartbeat": 1}) if accounts else []
    workers = db.jjc_sync_workers.count_documents(
        {"mode": "full", "heartbeat_at": {"$gte": now - 120}, "status": {"$ne": "stopped"}},
        maxTimeMS=2000)
    return state, list(docs), workers, now
