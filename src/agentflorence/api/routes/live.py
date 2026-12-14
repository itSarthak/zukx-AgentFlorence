"""The workflow's shape and, as server-sent events, what one branch is doing."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from agentflorence.api import history, live
from agentflorence.api.deps import ApiDeps

POLL_S = 0.5
# A stream ends once the branch is idle. A reconnect resends everything, so while a worker is on
# the branch it is left open for long stretches.
MAX_STREAM_S = 600.0


def router(deps: ApiDeps) -> APIRouter:
    routes = APIRouter(prefix="/api")

    @routes.get("/graph")
    def graph() -> dict[str, Any]:
        return live.graph()

    @routes.get("/calls/{call_id}")
    def call(call_id: str) -> dict[str, Any]:
        return history.call(deps, call_id)

    @routes.get("/branches/{branch_id}/live")
    async def feed(request: Request, branch_id: str, follow: bool = True) -> StreamingResponse:
        # An unknown branch is a 404, which cannot be said once the stream has started.
        await run_in_threadpool(live.require_branch, deps, branch_id)

        async def stream() -> AsyncIterator[str]:
            seen: dict[str, str] = {}
            waited = 0.0
            yield "retry: 1000\n\n"
            while True:
                items, idle = await run_in_threadpool(live.snapshot, deps, branch_id, seen)
                for item in items:
                    yield f"event: item\ndata: {json.dumps(item)}\n\n"
                if idle:
                    yield "event: end\ndata: {}\n\n"
                    return
                # Streams end on their own; the client reconnects and receives everything again.
                if not follow or waited >= MAX_STREAM_S or await request.is_disconnected():
                    return
                await asyncio.sleep(POLL_S)
                waited += POLL_S
                yield ": keep-alive\n\n"

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"}
        )

    return routes
