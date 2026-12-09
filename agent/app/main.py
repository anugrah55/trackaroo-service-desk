"""HTTP surface: POST /process for graders, /api/* for the cockpit, / and /app pages."""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # local runs; in Docker the env comes from compose / Space secrets

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.responses import FileResponse, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from . import llm  # noqa: E402
from .pipeline import _key, process  # noqa: E402

WEB = Path(__file__).resolve().parent.parent / "web"
app = FastAPI(title="Trackaroo Service Desk Agent")

RESULTS: dict[str, dict] = {}        # idempotency of /process itself: same thread -> same ticket
INFLIGHT: dict[str, asyncio.Future] = {}
FEED: list[dict] = []                # cockpit queue, newest last
LISTENERS: set[asyncio.Queue] = set()


def _publish(event: dict):
    for q in list(LISTENERS):
        q.put_nowait(event)


@app.get("/health")
async def health():
    cfg = llm.config()
    return {"status": "ok", "provider": cfg["provider"], "models": cfg["models"], "key_set": bool(cfg["key"])}


@app.post("/process")
async def process_thread(request: Request):
    thread = await request.json()
    if not isinstance(thread, dict) or "messages" not in thread or "thread_id" not in thread:
        raise HTTPException(400, "body must be a thread (see thread.schema.json)")
    key = _key(thread)
    if key in RESULTS:
        return RESULTS[key]["ticket"]
    if key in INFLIGHT:  # concurrent duplicate POST: wait for the first one
        return (await INFLIGHT[key])["ticket"]
    fut = asyncio.get_running_loop().create_future()
    INFLIGHT[key] = fut
    try:
        ticket, trace = await process(thread)
        rec = {"ticket": ticket, "trace": trace, "thread": thread, "received_at": time.time(),
               "handover": ticket["escalation"]["escalate"] or ticket["needs_human"]}
        RESULTS[key] = rec
        FEED.append(rec)
        del FEED[:-500]
        fut.set_result(rec)
        _publish({"type": "ticket", "data": rec})
        return ticket
    except Exception as e:
        fut.set_exception(e)
        raise
    finally:
        INFLIGHT.pop(key, None)


@app.get("/api/tickets")
async def tickets():
    return FEED


@app.post("/api/handover/{thread_id}")
async def handover(thread_id: str):
    for rec in FEED:
        if rec["ticket"]["thread_id"] == thread_id:
            rec["handover"] = not rec.get("handover")
            _publish({"type": "handover", "thread_id": thread_id, "handover": rec["handover"]})
            return {"thread_id": thread_id, "handover": rec["handover"]}
    raise HTTPException(404, "unknown thread")


@app.get("/api/events")
async def events():
    q: asyncio.Queue = asyncio.Queue()
    LISTENERS.add(q)

    async def gen():
        try:
            yield ": connected\n\n"
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=20)
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            LISTENERS.discard(q)

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/")
async def landing():
    return FileResponse(WEB / "landing" / "index.html")


@app.get("/app")
async def cockpit():
    return FileResponse(WEB / "app" / "index.html")


app.mount("/static", StaticFiles(directory=WEB), name="static")
