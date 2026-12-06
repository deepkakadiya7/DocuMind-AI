import asyncio

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from ..deps import current_user
from ..models import User
from ..services import events

router = APIRouter(prefix="/api", tags=["realtime"])


@router.get("/events")
async def stream(user: User = Depends(current_user)):
    """Server-Sent Events: document.queued / document.step / document.done / document.failed / activity."""
    queue = events.subscribe(user.id)

    async def gen():
        try:
            yield "retry: 3000\nevent: ready\ndata: {}\n\n"
            while True:
                try:
                    yield await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"  # keeps proxies from closing the stream
        finally:
            events.unsubscribe(user.id, queue)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
