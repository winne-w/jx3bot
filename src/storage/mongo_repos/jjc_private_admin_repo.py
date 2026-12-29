"""Synchronous operations run in the Bot's worker thread or the local ops CLI."""
from functools import lru_cache

from pymongo import MongoClient


@lru_cache(maxsize=1)
def database():
    import config
    return MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=2500, socketTimeoutMS=4000,
                       maxPoolSize=4, waitQueueTimeoutMS=2000).get_default_database()


def change(db, roster, changes, conditions=None):
    guard = {"_id": "main", "revision": roster["revision"]}
    guard.update(conditions or {})
    return db.tuilan_rosters.update_one(guard, changes).matched_count == 1


def totals(db, now):
    queue = db.jjc_sync_identity_queue
    return tuple(queue.count_documents(query, maxTimeMS=2500) for query in (
        {"status": "queued"}, {"status": "syncing"}, {"last_synced_at": {"$gte": now - 3600}}))
