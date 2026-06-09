"""FastAPI server — REST API + SSE for real-time tool_call updates."""

import asyncio
import json
from pathlib import Path
from typing import AsyncGenerator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from ccviz import db

app = FastAPI(title="ccviz", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Static frontend (served from ccviz/frontend/ if it exists) ───────────────

_FRONTEND_DIR = Path(__file__).parent / "frontend"
if _FRONTEND_DIR.exists():
    app.mount("/assets", StaticFiles(directory=_FRONTEND_DIR / "assets"), name="assets")


@app.get("/", response_class=HTMLResponse)
async def root():
    index = _FRONTEND_DIR / "index.html"
    if index.exists():
        return HTMLResponse(index.read_text())
    return HTMLResponse(_PLACEHOLDER_HTML)


# ── REST API ──────────────────────────────────────────────────────────────────

@app.get("/api/sessions")
async def get_sessions(limit: int = 50):
    db.init_schema()
    return db.list_sessions(limit=limit)


@app.get("/api/sessions/{session_id}/turns")
async def get_turns(session_id: str):
    db.init_schema()
    return db.list_turns(session_id)


@app.get("/api/turns/{turn_id}/tool_calls")
async def get_tool_calls(turn_id: int):
    db.init_schema()
    return db.list_tool_calls(turn_id)


@app.get("/api/tool_calls/{tool_call_id}")
async def get_tool_call(tool_call_id: int):
    db.init_schema()
    row = db.get_tool_call(tool_call_id)
    if row is None:
        raise HTTPException(status_code=404, detail="tool_call not found")
    return row


# ── SSE — incremental tool_call updates for a session ────────────────────────

@app.get("/api/sessions/{session_id}/stream")
async def stream_session(session_id: str):
    """
    SSE endpoint. Client connects once; server pushes new tool_call rows
    as they arrive. Polls SQLite every 2 seconds (lightweight, WAL-safe).

    Event format:
        event: tool_call
        data: <JSON of tool_call row>

        event: ping
        data: {}
    """
    db.init_schema()

    async def event_generator() -> AsyncGenerator[str, None]:
        # Start from the latest id already in the DB so we only push new rows
        existing = db.list_tool_calls_for_session(session_id)
        last_id = existing[-1]["id"] if existing else 0

        ping_counter = 0
        while True:
            await asyncio.sleep(2)

            new_rows = db.list_new_tool_calls_since(session_id, last_id)
            for row in new_rows:
                last_id = row["id"]
                yield f"event: tool_call\ndata: {json.dumps(row)}\n\n"

            ping_counter += 1
            if ping_counter >= 15:  # keepalive every ~30s
                yield "event: ping\ndata: {}\n\n"
                ping_counter = 0

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ── Placeholder UI (shown before frontend is built) ──────────────────────────

_PLACEHOLDER_HTML = """<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>ccviz</title>
  <style>
    body { font-family: monospace; background: #0d1117; color: #c9d1d9;
           display: flex; align-items: center; justify-content: center;
           height: 100vh; margin: 0; }
    .box { text-align: center; }
    h1 { font-size: 2rem; margin-bottom: 0.5rem; }
    p  { color: #8b949e; }
    a  { color: #58a6ff; }
  </style>
</head>
<body>
  <div class="box">
    <h1>ccviz</h1>
    <p>Server is running. Frontend not built yet.</p>
    <p>API available at <a href="/api/sessions">/api/sessions</a></p>
    <p>API docs at <a href="/docs">/docs</a></p>
  </div>
</body>
</html>
"""
