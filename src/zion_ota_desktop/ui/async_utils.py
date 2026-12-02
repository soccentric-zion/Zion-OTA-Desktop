from __future__ import annotations

import asyncio
from typing import Awaitable, Callable

from zion_ota_desktop.core.ota_client import OtaError
from zion_ota_desktop.core.ssh_tunnel import TunnelError

_tasks: set = set()


def user_message(e: BaseException) -> str:
    if isinstance(e, (OtaError, TunnelError)):
        return str(e)
    return f"Unexpected error: {type(e).__name__}: {e}"


def spawn(coro: Awaitable, on_error: Callable[[str], None] | None = None) -> asyncio.Future:
    """Runs a coroutine from a Qt slot; errors become a user-facing message, never a lost exception."""
    async def run():
        try:
            return await coro
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - surfaced to the user
            if on_error:
                on_error(user_message(e))
            else:
                raise
    t = asyncio.ensure_future(run())
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)
    return t
