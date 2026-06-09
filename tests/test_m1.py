"""M1 smoke test — db schema + hook handler round-trip."""

import io
import json
import tempfile
from pathlib import Path
from unittest import mock

import pytest


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test.sqlite"
    monkeypatch.setattr("ccviz.db.DB_PATH", db_path)
    yield db_path


def test_schema_creates_tables(tmp_db):
    import sqlite3
    from ccviz import db

    db.init_schema()
    conn = sqlite3.connect(tmp_db)
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()}
    assert {"sessions", "turns", "tool_calls"} <= tables
    conn.close()


def test_upsert_session(tmp_db):
    from ccviz import db

    db.init_schema()
    db.upsert_session("sess-1", "/home/user/project")
    sessions = db.list_sessions()
    assert len(sessions) == 1
    assert sessions[0]["id"] == "sess-1"
    assert sessions[0]["status"] == "active"


def _make_stdin(payload: dict):
    return io.StringIO(json.dumps(payload))


def test_pre_post_hook_roundtrip(tmp_db, tmp_path):
    from ccviz import db
    from ccviz.hooks import handle_pre, handle_post

    state_dir = tmp_path / "ccviz_state"
    pre_payload = {
        "session_id": "sess-abc",
        "tool_name": "Bash",
        "tool_input": {"command": "ls -la"},
        "cwd": "/tmp",
        "hook_event_name": "PreToolUse",
    }
    post_payload = {
        "session_id": "sess-abc",
        "tool_name": "Bash",
        "tool_input": {"command": "ls -la"},
        "tool_response": "file1.txt\nfile2.txt",
        "cwd": "/tmp",
        "hook_event_name": "PostToolUse",
    }

    with mock.patch("ccviz.hooks._STATE_DIR", state_dir):
        handle_pre(pre_payload)

    with mock.patch("ccviz.hooks._STATE_DIR", state_dir):
        handle_post(post_payload)

    turns = db.list_turns("sess-abc")
    assert len(turns) == 1

    tool_calls = db.list_tool_calls(turns[0]["id"])
    assert len(tool_calls) == 1
    tc = tool_calls[0]
    assert tc["tool_name"] == "Bash"
    assert tc["tool_type"] == "shell"
    assert tc["status"] == "done"
    assert "ls -la" in tc["input_raw"]
    assert "file1.txt" in tc["output_raw"]
    assert tc["duration_ms"] is not None


def test_classify_tool():
    from ccviz.db import classify_tool

    assert classify_tool("Bash") == "shell"
    assert classify_tool("Read") == "file_read"
    assert classify_tool("Write") == "file_write"
    assert classify_tool("Edit") == "file_edit"
    assert classify_tool("Grep") == "file_search"
    assert classify_tool("Agent") == "agent"
    assert classify_tool("Task") == "agent"
    assert classify_tool("Skill") == "skill"
    assert classify_tool("WebSearch") == "search"
    assert classify_tool("AskUserQuestion") == "interaction"
    assert classify_tool("SomethingUnknown") == "other"


def test_end_session(tmp_db):
    from ccviz import db

    db.init_schema()
    db.upsert_session("sess-end", "/tmp")
    db.end_session("sess-end")
    sessions = db.list_sessions()
    assert sessions[0]["status"] == "ended"
