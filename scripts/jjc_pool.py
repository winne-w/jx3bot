"""Run one account and handle its versioned validation requests."""
import asyncio
import signal
import sys

import config
from src.infra.mongo import close_mongo, init_mongo
from src.services.jx3.jjc_account_runtime import database, eligible, load_roster, process_probe, slots
from src.services.jx3.jjc_sync_worker_runtime import _run_worker
from src.services.jx3.jjc_pause import blocked


async def run(key):
    ids = slots(key)
    await init_mongo(config.MONGO_URI)
    db = database()
    stop = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)
    workers = {}
    try:
        while not stop.is_set():
            doc = await asyncio.to_thread(load_roster, db)
            if doc and doc.get("external") and doc.get("independent"):
                await asyncio.to_thread(process_probe, db, key)
                if key in eligible(doc):
                    for wid in ids:
                        if not blocked(doc, wid) and (wid not in workers or workers[wid].done()):
                            workers[wid] = asyncio.create_task(_run_worker(wid))
            try:
                await asyncio.wait_for(stop.wait(), 2)
            except asyncio.TimeoutError:
                pass
    finally:
        for task in workers.values():
            task.cancel()
        await asyncio.gather(*workers.values(), return_exceptions=True)
        await close_mongo()


if __name__ == "__main__":
    asyncio.run(run(sys.argv[1]))
