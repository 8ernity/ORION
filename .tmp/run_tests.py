"""Test-only loop for this host, which denies asyncio's loopback wakeup socket.

Does not enable socket I/O or alter application event loops. GitHub HTTP tests
using it remain fixture tests, never live network verification.
"""
import asyncio
import selectors
import sys
import threading

import pytest


class MemorySelector(selectors.SelectSelector):
    def __init__(self):
        super().__init__()
        self.wakeup = threading.Event()

    def select(self, timeout=None):
        if self.get_map():
            raise RuntimeError("Network I/O unavailable in fixture test loop")
        self.wakeup.wait(timeout)
        self.wakeup.clear()
        return []


class MemoryLoop(asyncio.SelectorEventLoop):
    def __init__(self):
        super().__init__(MemorySelector())

    def _make_self_pipe(self):
        pass

    def _write_to_self(self):
        self._selector.wakeup.set()

    def _close_self_pipe(self):
        pass

    async def create_connection(self, *args, **kwargs):
        raise PermissionError("Outbound socket connections are unavailable in this test environment")


class MemoryPolicy(asyncio.DefaultEventLoopPolicy):
    def new_event_loop(self):
        return MemoryLoop()


asyncio.set_event_loop_policy(MemoryPolicy())
raise SystemExit(pytest.main(sys.argv[1:]))
