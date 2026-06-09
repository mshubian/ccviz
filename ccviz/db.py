"""SQLite layer — schema, connection, and query helpers."""

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

DB_PATH = Path.home() / ".ccviz" / "db.sqlite"


def get_db_path() -> Path:
    return DB_PATH


@contextmanager
def connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema() -> None:
    with connection() as conn:
        conn.executescript("""
            -- ensure tables exist (idempotent)
        """)

    # Run migrations outside executescript so errors can be caught individually
    with connection() as conn:
        existing_cols = {r[1] for r in conn.execute("PRAGMA table_info(tool_calls)").fetchall()}
        if existing_cols and "node_type" not in existing_cols:
            conn.execute("ALTER TABLE tool_calls ADD COLUMN node_type TEXT NOT NULL DEFAULT 'tool'")
        if existing_cols and "parallel_group_id" not in existing_cols:
            conn.execute("ALTER TABLE tool_calls ADD COLUMN parallel_group_id TEXT")
        if existing_cols and "llm_meta" not in existing_cols:
            conn.execute("ALTER TABLE tool_calls ADD COLUMN llm_meta TEXT")

    with connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
                id              TEXT PRIMARY KEY,
                project_path    TEXT NOT NULL DEFAULT '',
                started_at      INTEGER NOT NULL,
                last_active_at  INTEGER NOT NULL,
                status          TEXT NOT NULL DEFAULT 'active'
            );

            CREATE TABLE IF NOT EXISTS turns (
                id                   INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id           TEXT NOT NULL REFERENCES sessions(id),
                seq                  INTEGER NOT NULL,
                user_message_summary TEXT NOT NULL DEFAULT '',
                started_at           INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tool_calls (
                id                   INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id           TEXT NOT NULL REFERENCES sessions(id),
                turn_id              INTEGER REFERENCES turns(id),
                seq                  INTEGER NOT NULL DEFAULT 0,
                tool_name            TEXT NOT NULL,
                tool_type            TEXT NOT NULL DEFAULT 'other',
                node_type            TEXT NOT NULL DEFAULT 'tool',
                parallel_group_id    TEXT,
                llm_meta             TEXT,
                input_summary        TEXT NOT NULL DEFAULT '',
                input_raw            TEXT NOT NULL DEFAULT '',
                output_summary       TEXT NOT NULL DEFAULT '',
                output_raw           TEXT NOT NULL DEFAULT '',
                status               TEXT NOT NULL DEFAULT 'pending',
                started_at           INTEGER NOT NULL,
                ended_at             INTEGER,
                duration_ms          INTEGER,
                parent_tool_call_id  INTEGER REFERENCES tool_calls(id)
            );


            CREATE INDEX IF NOT EXISTS idx_tool_calls_session
                ON tool_calls(session_id, started_at);
            CREATE INDEX IF NOT EXISTS idx_tool_calls_turn
                ON tool_calls(turn_id);
            CREATE INDEX IF NOT EXISTS idx_turns_session
                ON turns(session_id, seq);
        """)


# ── Tool type classification ──────────────────────────────────────────────────

_TOOL_TYPE_MAP: dict[str, str] = {
    # File ops
    "Read": "file_read",
    "Write": "file_write",
    "Edit": "file_edit",
    "NotebookEdit": "file_edit",
    "Glob": "file_search",
    "Grep": "file_search",
    "Ls": "file_search",
    # Shell
    "Bash": "shell",
    # Web
    "WebSearch": "search",
    "WebFetch": "search",
    # Agent — sub-workflow dispatch (separate category)
    "Agent": "agent",
    "Task": "agent",
    # Skill — skill loading/invocation (separate category)
    "Skill": "skill",
    # Interaction — requires user input
    "AskUserQuestion": "interaction",
    "EnterPlanMode": "interaction",
    "ExitPlanMode": "interaction",
    "TodoWrite": "interaction",
    "TodoRead": "interaction",
    # Memory (Tool sub-type)
    "MemoryWrite": "memory",
    "MemoryRead": "memory",
}


def classify_tool(name: str) -> str:
    return _TOOL_TYPE_MAP.get(name, "other")


# ── Write helpers (called from hooks.py) ─────────────────────────────────────

def now_ms() -> int:
    return int(time.time() * 1000)


def upsert_session(session_id: str, project_path: str) -> None:
    ts = now_ms()
    with connection() as conn:
        conn.execute("""
            INSERT INTO sessions (id, project_path, started_at, last_active_at, status)
            VALUES (?, ?, ?, ?, 'active')
            ON CONFLICT(id) DO UPDATE SET
                last_active_at = excluded.last_active_at
        """, (session_id, project_path, ts, ts))


def end_session(session_id: str) -> None:
    with connection() as conn:
        conn.execute("""
            UPDATE sessions SET status = 'ended', last_active_at = ?
            WHERE id = ?
        """, (now_ms(), session_id))


def create_new_turn(session_id: str, user_message_summary: str = "") -> int:
    """Create a fresh turn (called on UserPromptSubmit)."""
    with connection() as conn:
        seq_row = conn.execute("""
            SELECT COALESCE(MAX(seq), -1) + 1 AS next_seq
            FROM turns WHERE session_id = ?
        """, (session_id,)).fetchone()
        next_seq = seq_row["next_seq"]
        cur = conn.execute("""
            INSERT INTO turns (session_id, seq, user_message_summary, started_at)
            VALUES (?, ?, ?, ?)
        """, (session_id, next_seq, user_message_summary[:120], now_ms()))
        return cur.lastrowid


def get_or_create_current_turn(session_id: str) -> int:
    """Return the id of the latest turn, creating one if none exists yet."""
    with connection() as conn:
        row = conn.execute("""
            SELECT id FROM turns
            WHERE session_id = ?
            ORDER BY seq DESC LIMIT 1
        """, (session_id,)).fetchone()

        if row:
            return row["id"]

        # No turn yet — create a placeholder (edge case: tool fired before UserPromptSubmit)
        cur = conn.execute("""
            INSERT INTO turns (session_id, seq, user_message_summary, started_at)
            VALUES (?, 0, '', ?)
        """, (session_id, now_ms()))
        return cur.lastrowid


def insert_thinking_node(
    session_id: str,
    turn_id: int,
    node_type: str,      # "thinking" | "planning"
    content: str,
    seq: int,
) -> int:
    """Insert a thinking or planning node (no tool invocation, just LLM reasoning)."""
    ts = now_ms()
    summary = content[:120] if content else ""
    with connection() as conn:
        cur = conn.execute("""
            INSERT INTO tool_calls
                (session_id, turn_id, seq, tool_name, tool_type, node_type,
                 input_summary, input_raw, status, started_at, ended_at, duration_ms)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'done', ?, ?, 0)
        """, (session_id, turn_id, seq, node_type, node_type, node_type,
              summary, content, ts, ts))
        return cur.lastrowid


def insert_tool_call_pre(
    session_id: str,
    turn_id: int,
    tool_name: str,
    input_raw: str,
    parent_tool_call_id: int | None = None,
    parallel_group_id: str | None = None,
) -> int:
    """Insert a tool_call row at PreToolUse time; returns its id."""
    ts = now_ms()
    tool_type = classify_tool(tool_name)
    input_summary = input_raw[:120] if input_raw else ""

    with connection() as conn:
        seq_row = conn.execute("""
            SELECT COALESCE(MAX(seq), -1) + 1 AS next_seq
            FROM tool_calls WHERE turn_id = ?
        """, (turn_id,)).fetchone()
        next_seq = seq_row["next_seq"]

        cur = conn.execute("""
            INSERT INTO tool_calls
                (session_id, turn_id, seq, tool_name, tool_type, node_type,
                 parallel_group_id, input_summary, input_raw, status, started_at,
                 parent_tool_call_id)
            VALUES (?, ?, ?, ?, ?, 'tool', ?, ?, ?, 'running', ?, ?)
        """, (session_id, turn_id, next_seq, tool_name, tool_type,
              parallel_group_id, input_summary, input_raw, ts, parent_tool_call_id))
        return cur.lastrowid


def update_tool_call_post(
    tool_call_id: int,
    output_raw: str,
    status: str = "done",
) -> None:
    """Update a tool_call row at PostToolUse time."""
    ts = now_ms()
    output_capped = output_raw[:50_000] if output_raw else ""
    output_summary = output_raw[:120] if output_raw else ""

    with connection() as conn:
        conn.execute("""
            UPDATE tool_calls SET
                output_raw     = ?,
                output_summary = ?,
                status         = ?,
                ended_at       = ?,
                duration_ms    = (? - started_at)
            WHERE id = ?
        """, (output_capped, output_summary, status, ts, ts, tool_call_id))


# ── Read helpers (called from server.py) ─────────────────────────────────────

def list_sessions(limit: int = 50) -> list[dict[str, Any]]:
    with connection() as conn:
        rows = conn.execute("""
            SELECT s.*,
                   COUNT(DISTINCT t.id)  AS turn_count,
                   COUNT(DISTINCT tc.id) AS tool_call_count
            FROM sessions s
            LEFT JOIN turns t      ON t.session_id  = s.id
            LEFT JOIN tool_calls tc ON tc.session_id = s.id
            GROUP BY s.id
            ORDER BY s.last_active_at DESC
            LIMIT ?
        """, (limit,)).fetchall()
        return [dict(r) for r in rows]


def list_turns(session_id: str) -> list[dict[str, Any]]:
    with connection() as conn:
        rows = conn.execute("""
            SELECT t.*,
                   COUNT(tc.id) AS tool_call_count
            FROM turns t
            LEFT JOIN tool_calls tc ON tc.turn_id = t.id
            WHERE t.session_id = ?
            GROUP BY t.id
            ORDER BY t.seq
        """, (session_id,)).fetchall()
        return [dict(r) for r in rows]


def list_tool_calls(turn_id: int) -> list[dict[str, Any]]:
    with connection() as conn:
        rows = conn.execute("""
            SELECT * FROM tool_calls
            WHERE turn_id = ?
            ORDER BY seq
        """, (turn_id,)).fetchall()
        return [dict(r) for r in rows]


def get_tool_call(tool_call_id: int) -> dict[str, Any] | None:
    with connection() as conn:
        row = conn.execute(
            "SELECT * FROM tool_calls WHERE id = ?", (tool_call_id,)
        ).fetchone()
        return dict(row) if row else None


def list_tool_calls_for_session(session_id: str) -> list[dict[str, Any]]:
    with connection() as conn:
        rows = conn.execute("""
            SELECT * FROM tool_calls
            WHERE session_id = ?
            ORDER BY id
        """, (session_id,)).fetchall()
        return [dict(r) for r in rows]


def list_new_tool_calls_since(session_id: str, since_id: int) -> list[dict[str, Any]]:
    """Used by SSE to poll for incremental updates."""
    with connection() as conn:
        rows = conn.execute("""
            SELECT * FROM tool_calls
            WHERE session_id = ? AND id > ?
            ORDER BY id
        """, (session_id, since_id)).fetchall()
        return [dict(r) for r in rows]
