"""SSE framing (API.md section 1): `event:`/`id:`/`data:` frames and a `: ping` comment every
15 s so proxies and browsers keep an idle stream open."""

import asyncio
import contextlib
from collections.abc import AsyncIterator

from app.agent.events import SseEnvelope

PING_INTERVAL_S = 15.0
PING_FRAME = ": ping\n\n"
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def format_frame(ev: SseEnvelope) -> str:
    return f"event: {ev.event}\nid: {ev.seq}\ndata: {ev.model_dump_json()}\n\n"


async def frames(events: AsyncIterator[SseEnvelope]) -> AsyncIterator[str]:
    async for ev in events:
        yield format_frame(ev)


async def with_pings(
    source: AsyncIterator[str], interval: float = PING_INTERVAL_S
) -> AsyncIterator[str]:
    """Yield `source` items, inserting a ping whenever it is silent for `interval` seconds.

    The source runs in its own task so a wait never loses an item. On cancellation (client
    disconnect) the pending read is cancelled and awaited first, so the source's own cleanup
    (marking the run 'cancelled') has run before this generator finishes."""
    it = source.__aiter__()
    pending: asyncio.Future | None = None
    try:
        while True:
            if pending is None:
                pending = asyncio.ensure_future(anext(it))
            done, _ = await asyncio.wait({pending}, timeout=interval)
            if not done:
                yield PING_FRAME
                continue
            fut, pending = pending, None
            try:
                item = fut.result()
            except StopAsyncIteration:
                return
            yield item
    finally:
        if pending is not None:
            pending.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await pending
        aclose = getattr(it, "aclose", None)
        if aclose is not None:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await aclose()
