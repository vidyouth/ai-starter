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

    The whole source runs in ONE pump task that feeds a queue. One task matters: the agent runner
    holds an `asyncio.timeout` across its yields, and that timeout cancels the task that entered
    it, so the source must not hop between tasks. On cancellation (client disconnect) the pump is
    cancelled and awaited first, so the source's own cleanup (marking the run 'cancelled') has run
    before this generator finishes."""
    queue: asyncio.Queue[tuple[str, object]] = asyncio.Queue(maxsize=1)
    it = source.__aiter__()

    async def pump() -> None:
        try:
            async for item in it:
                await queue.put(("item", item))
            await queue.put(("end", None))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await queue.put(("error", exc))
        finally:
            aclose = getattr(it, "aclose", None)
            if aclose is not None:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await aclose()

    task = asyncio.ensure_future(pump())
    try:
        while True:
            try:
                kind, value = await asyncio.wait_for(queue.get(), timeout=interval)
            except TimeoutError:
                yield PING_FRAME
                continue
            if kind == "end":
                return
            if kind == "error":
                raise value  # type: ignore[misc]
            yield value  # type: ignore[misc]
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
