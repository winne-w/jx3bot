import asyncio
import logging
import socket
from pathlib import Path
from typing import List

import config as cfg
from src.infra.managed_task import supervise_forever
from src.services.jx3.singletons import jjc_match_data_sync_service

logger = logging.getLogger(__name__)

_TASKS: List[asyncio.Task] = []
_DISPATCHER_TASKS: List[asyncio.Task] = []

_RESTART_BACKOFF_INITIAL = 1.0
_RESTART_BACKOFF_MAX = 60.0
_HEALTHY_RESET_SECONDS = 60.0
_AUTO_PAUSED_SLEEP_SECONDS = 10.0


def _build_worker_id(index: int) -> str:
    host = socket.gethostname()
    return f"bot:{host}:{index}"


async def _run_worker(worker_id: str) -> None:
    await supervise_forever(
        lambda: jjc_match_data_sync_service.run_worker(
            mode="full",
            worker_id=worker_id,
        ),
        name=f"Bot-managed JJC sync worker (worker_id={worker_id})",
        logger_obj=logger,
        initial_backoff=_RESTART_BACKOFF_INITIAL,
        max_backoff=_RESTART_BACKOFF_MAX,
        healthy_reset_seconds=_HEALTHY_RESET_SECONDS,
        auto_paused_sleep=_AUTO_PAUSED_SLEEP_SECONDS,
    )


async def _run_dispatcher() -> None:
    await supervise_forever(
        lambda: jjc_match_data_sync_service.run_dispatcher(),
        name="Bot-managed JJC sync dispatcher",
        logger_obj=logger,
        initial_backoff=_RESTART_BACKOFF_INITIAL,
        max_backoff=_RESTART_BACKOFF_MAX,
        healthy_reset_seconds=_HEALTHY_RESET_SECONDS,
        auto_paused_sleep=_AUTO_PAUSED_SLEEP_SECONDS,
    )


async def _monitor_accounts():
    from src.services.jx3.jjc_account_runtime import database, load_roster, notify
    while True:
        try:
            db = await asyncio.to_thread(database)
            await notify(db, await asyncio.to_thread(load_roster, db) or {})
        except Exception:
            logger.warning("JJC notification poll failed")
        await asyncio.sleep(5)


async def start_jjc_sync_workers() -> None:
    global _TASKS

    active_tasks = [task for task in _TASKS if not task.done()]
    if active_tasks:
        _TASKS = active_tasks
        logger.warning(f"Bot-managed JJC sync workers already running: count={len(_TASKS)}")
        return

    try:
        worker_count = int(getattr(cfg, "JJC_SYNC_WORKER_COUNT", 0))
    except (TypeError, ValueError):
        logger.error("Invalid JJC_SYNC_WORKER_COUNT, skip bot-managed workers")
        _TASKS = []
        return

    if worker_count < 0:
        logger.error(f"Invalid JJC_SYNC_WORKER_COUNT={worker_count}, skip bot-managed workers")
        _TASKS = []
        return

    if worker_count == 0:
        _TASKS = []
        logger.info("Bot-managed JJC sync workers disabled")
        return

    if (Path(__file__).resolve().parents[3] / ".jjc-external").is_file():
        _TASKS = [asyncio.create_task(_monitor_accounts())]
        logger.info("External JJC workers, Bot notifications only")
        return
    _TASKS = [
        asyncio.create_task(_run_worker(_build_worker_id(index)))
        for index in range(worker_count)
    ]
    logger.info(f"Started bot-managed JJC sync workers: count={worker_count}")


async def start_jjc_sync_dispatcher() -> None:
    global _DISPATCHER_TASKS

    active_tasks = [task for task in _DISPATCHER_TASKS if not task.done()]
    if active_tasks:
        _DISPATCHER_TASKS = active_tasks
        logger.warning("Bot-managed JJC sync dispatcher already running")
        return

    enabled = int(getattr(cfg, "JJC_SYNC_DISPATCHER_ENABLED", 1))
    if enabled <= 0:
        _DISPATCHER_TASKS = []
        logger.info("Bot-managed JJC sync dispatcher disabled")
        return

    _DISPATCHER_TASKS = [asyncio.create_task(_run_dispatcher())]
    logger.info("Started bot-managed JJC sync dispatcher")


async def stop_jjc_sync_workers() -> None:
    global _TASKS

    tasks = [task for task in _TASKS if not task.done()]
    _TASKS = []
    if not tasks:
        return

    for task in tasks:
        task.cancel()

    try:
        results = await asyncio.gather(*tasks, return_exceptions=True)
    except Exception as exc:
        logger.warning(f"Failed to stop bot-managed JJC sync workers: error={exc}")
        return

    for result in results:
        if isinstance(result, Exception) and not isinstance(result, asyncio.CancelledError):
            logger.warning(f"Bot-managed JJC sync worker stopped with error: error={result}")


async def stop_jjc_sync_dispatcher() -> None:
    global _DISPATCHER_TASKS

    tasks = [task for task in _DISPATCHER_TASKS if not task.done()]
    _DISPATCHER_TASKS = []
    if not tasks:
        return

    for task in tasks:
        task.cancel()

    try:
        results = await asyncio.gather(*tasks, return_exceptions=True)
    except Exception as exc:
        logger.warning(f"Failed to stop bot-managed JJC sync dispatcher: error={exc}")
        return

    for result in results:
        if isinstance(result, Exception) and not isinstance(result, asyncio.CancelledError):
            logger.warning(f"Bot-managed JJC sync dispatcher stopped with error: error={result}")
