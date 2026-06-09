"""M2/M3 smoke test — REST API endpoints."""

import json
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from ccviz.server import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr("ccviz.db.DB_PATH", tmp_path / "test.sqlite")


def _seed_data():
    import tempfile
    from ccviz import db
    from ccviz.hooks import handle_pre, handle_post

    state_dir = __import__("pathlib").Path(tempfile.mkdtemp())

    for tool in ["Read", "Bash", "Edit"]:
        pre = {
            "session_id": "sess-test",
            "tool_name": tool,
            "tool_input": {"tool": tool},
            "cwd": "/tmp/myproject",
        }
        post = {**pre, "tool_response": f"result of {tool}"}

        with mock.patch("ccviz.hooks._STATE_DIR", state_dir):
            handle_pre(pre)
        with mock.patch("ccviz.hooks._STATE_DIR", state_dir):
            handle_post(post)


def test_get_sessions_empty():
    r = client.get("/api/sessions")
    assert r.status_code == 200
    assert r.json() == []


def test_get_sessions_with_data():
    _seed_data()
    r = client.get("/api/sessions")
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 1
    assert data[0]["id"] == "sess-test"
    assert data[0]["project_path"] == "/tmp/myproject"
    assert data[0]["tool_call_count"] == 3


def test_get_turns():
    _seed_data()
    r = client.get("/api/sessions/sess-test/turns")
    assert r.status_code == 200
    turns = r.json()
    assert len(turns) >= 1
    assert turns[0]["tool_call_count"] == 3


def test_get_tool_calls():
    _seed_data()
    turns = client.get("/api/sessions/sess-test/turns").json()
    turn_id = turns[0]["id"]

    r = client.get(f"/api/turns/{turn_id}/tool_calls")
    assert r.status_code == 200
    tcs = r.json()
    assert len(tcs) == 3
    assert {tc["tool_name"] for tc in tcs} == {"Read", "Bash", "Edit"}
    assert all(tc["status"] == "done" for tc in tcs)


def test_get_tool_call_detail():
    _seed_data()
    turns = client.get("/api/sessions/sess-test/turns").json()
    tcs = client.get(f"/api/turns/{turns[0]['id']}/tool_calls").json()
    tc_id = tcs[0]["id"]

    r = client.get(f"/api/tool_calls/{tc_id}")
    assert r.status_code == 200
    assert "input_raw" in r.json()
    assert "output_raw" in r.json()


def test_get_tool_call_not_found():
    r = client.get("/api/tool_calls/99999")
    assert r.status_code == 404


def test_root_returns_html():
    r = client.get("/")
    assert r.status_code == 200
    assert "ccviz" in r.text
