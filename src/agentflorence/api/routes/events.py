"""Server-sent status events, resumable with Last-Event-ID (FR-047)."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Header, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from agentflorence.api import service
from agentflorence.api.deps import ApiDeps

POLL_S = 0.5
MAX_STREAM_S = 25.0


def _frame(event: dict[str, Any]) -> str:
    return f"id: {event['id']}\nevent: status\ndata: {json.dumps(event)}\n\n"


def router(deps: ApiDeps) -> APIRouter:
    routes = APIRouter(prefix="/api")

    @routes.get("/events")
    async def events(
        request: Request,
        run: str | None = None,
        after: int = 0,
        follow: bool = True,
        last_event_id: str | None = Header(default=None),
    ) -> StreamingResponse:
        start = int(last_event_id) if last_event_id and last_event_id.isdigit() else after

        async def stream() -> AsyncIterator[str]:
            seen, waited = start, 0.0
            yield "retry: 1000\n\n"
            while True:
                for event in await run_in_threadpool(service.events, deps, run, seen):
                    seen = event["id"]
                    yield _frame(event)
                # Streams end on their own; the client reconnects with the last id it saw.
                if not follow or waited >= MAX_STREAM_S or await request.is_disconnected():
                    return
                await asyncio.sleep(POLL_S)
                waited += POLL_S
                yield ": keep-alive\n\n"

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"}
        )

    return routes
