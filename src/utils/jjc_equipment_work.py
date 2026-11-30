"""Bounded ownership of CPU work; cancelled waiters never free a running slot."""
import asyncio


class EquipmentWorkBusy(RuntimeError):
    pass


class BoundedEquipmentWork:
    def __init__(self, limit=4, max_pending=None):
        self.limit = limit
        self.max_pending = limit if max_pending is None else max_pending
        self.slots = None
        self.tasks = set()
        self.closed = False

    async def run(self, function, *args, **kwargs):
        if self.closed or len(self.tasks) >= self.max_pending:
            raise EquipmentWorkBusy("equipment_work_busy")
        # Python 3.9 binds Semaphore to the constructing event loop.
        # Singletons are imported before uvicorn creates its running loop.
        if self.slots is None:
            self.slots = asyncio.Semaphore(self.limit)
        async def execute():
            async with self.slots:
                return await asyncio.to_thread(function, *args, **kwargs)
        task = asyncio.create_task(execute())
        self.tasks.add(task)
        def finished(done):
            self.tasks.discard(done)
            if not done.cancelled():
                done.exception()
        task.add_done_callback(finished)
        # Cancellation affects the waiter, not the thread or its occupancy.
        return await asyncio.shield(task)

    async def close(self):
        self.closed = True
        if self.tasks:
            await asyncio.gather(*list(self.tasks), return_exceptions=True)
