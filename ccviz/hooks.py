"""
Hook handler called by Claude Code at PreToolUse / PostToolUse / Stop.

Invoked as:  python -m ccviz.hooks <phase>

Claude Code sends a JSON payload via stdin:

PreToolUse / PostToolUse:
  {
    "session_id": "...",
    "cwd": "...",
    "transcript_path": "~/.claude/projects/.../session.jsonl",
    "tool_name": "Bash",
    "tool_input": {...},
    "tool_response": "...",       # PostToolUse only
    "hook_event_name": "PreToolUse"
  }

Stop:
  { "session_id": "...", "cwd": "..." }
"""

import json
import sys
import tempfile
import uuid
from pathlib import Path

_STATE_DIR = Path(tempfile.gettempdir()) / "ccviz_state"


def _read_payload() -> dict:
    try:
        raw = sys.stdin.read()
        if raw.strip():
            return json.loads(raw)
    except Exception:
        pass
    return {}


def _state_path(session_id: str) -> Path:
    _STATE_DIR.mkdir(parents=True, exist_ok=True)
    return _STATE_DIR / f"{session_id}.json"


def _read_state(session_id: str) -> dict:
    p = _state_path(session_id)
    if p.exists():
        try:
            return json.loads(p.read_text())
        except Exception:
            return {}
    return {}


def _write_state(session_id: str, state: dict) -> None:
    _state_path(session_id).write_text(json.dumps(state))


# ── Transcript reader ─────────────────────────────────────────────────────────

def _read_transcript(transcript_path: str) -> list[dict]:
    p = Path(transcript_path).expanduser()
    if not p.exists():
        return []
    entries = []
    try:
        with p.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        entries.append(json.loads(line))
                    except Exception:
                        pass
    except Exception:
        pass
    return entries


def _inputs_match(a: dict, b: dict) -> bool:
    """Loose match: at least one key-value pair matches."""
    if not a or not b:
        return True
    for k in set(a.keys()) & set(b.keys()):
        if str(a[k])[:80] == str(b[k])[:80]:
            return True
    return False


def _find_context_for_tool(
    transcript: list[dict],
    tool_name: str,
    tool_input: dict,
    occurrence_index: int,
) -> tuple | None:
    """
    Scan transcript for the n-th occurrence of tool_name+tool_input.

    Returns a tuple:
      (llm_meta, parallel_group_id, msg_idx, n_parallel)

      llm_meta: dict with model, tokens_in, tokens_out, thinking, planning
      parallel_group_id: shared UUID if parallel calls, else None
      msg_idx: index of the assistant message containing this tool_use
      n_parallel: number of tool_use blocks in same assistant message
    """
    # Build a list of (transcript_idx, msg_entry) for all assistant messages
    # so we can look ahead in transcript for user timestamps
    msg_entries: list[tuple[int, dict]] = []

    for t_idx, raw in enumerate(transcript):
        if raw.get("type") != "assistant":
            continue
        msg = raw.get("message", {})
        content = msg.get("content", [])
        ts_str = raw.get("timestamp", "")
        if not isinstance(content, list):
            msg_entries.append((t_idx, {"meta": {}, "blocks": [], "ts": ts_str}))
            continue
        msg_entries.append((t_idx, {
            "meta": {
                "model": msg.get("model", ""),
                "usage": msg.get("usage", {}),
            },
            "blocks": content,
            "ts": ts_str,
        }))

    # Find the n-th occurrence of this tool_use across all assistant messages
    match_count = 0
    for msg_idx, (t_idx, entry) in enumerate(msg_entries):
        for block in entry["blocks"]:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            if block.get("name") != tool_name:
                continue
            b_input = block.get("input", {})
            if not _inputs_match(b_input, tool_input):
                continue
            if match_count == occurrence_index:
                # Found our target — collect context from this assistant message
                meta = entry["meta"]
                usage = meta.get("usage", {})

                thinking_parts = []
                planning_parts = []
                tool_decisions = []  # what tools Claude decided to call
                for b in entry["blocks"]:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "thinking":
                        thinking_parts.append(b.get("thinking", ""))
                    elif b.get("type") == "text":
                        t = b.get("text", "").strip()
                        if t:
                            planning_parts.append(t)
                    elif b.get("type") == "tool_use":
                        tool_decisions.append(f'{b.get("name")}({json.dumps(b.get("input", {}), ensure_ascii=False)[:80]})')

                # Parse timestamp for LLM started_at
                ts_str = entry.get("ts", "")
                llm_started_ms = None
                if ts_str:
                    try:
                        from datetime import datetime, timezone
                        dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                        llm_started_ms = int(dt.timestamp() * 1000)
                    except Exception:
                        pass

                # Look ahead in transcript (from t_idx) for next user entry
                # Its timestamp ≈ when LLM response was fully received
                llm_ended_ms = None
                for ahead in transcript[t_idx + 1:]:
                    if ahead.get("type") == "user":
                        ahead_ts = ahead.get("timestamp", "")
                        if ahead_ts:
                            try:
                                from datetime import datetime
                                dt2 = datetime.fromisoformat(ahead_ts.replace("Z", "+00:00"))
                                llm_ended_ms = int(dt2.timestamp() * 1000)
                            except Exception:
                                pass
                        break

                llm_meta = {
                    "model": meta.get("model", ""),
                    "tokens_in": usage.get("input_tokens", 0) + usage.get("cache_read_input_tokens", 0),
                    "tokens_out": usage.get("output_tokens", 0),
                    "thinking": "\n\n".join(thinking_parts),
                    "planning": "\n\n".join(planning_parts),
                    "tool_decisions": tool_decisions,
                    "started_ms": llm_started_ms,
                    "ended_ms": llm_ended_ms,
                }

                # Parallel detection
                n_parallel = sum(
                    1 for b in entry["blocks"]
                    if isinstance(b, dict) and b.get("type") == "tool_use"
                )

                return llm_meta, msg_idx, n_parallel  # t_idx no longer needed externally

            match_count += 1

    return None


# ── Hook handlers ─────────────────────────────────────────────────────────────

def handle_pre(payload: dict) -> None:
    from ccviz import db

    session_id = payload.get("session_id", "unknown")
    tool_name = payload.get("tool_name", "unknown")
    tool_input = payload.get("tool_input", {})
    input_raw = json.dumps(tool_input, ensure_ascii=False) if isinstance(tool_input, dict) else str(tool_input)
    project_path = payload.get("cwd", "")
    transcript_path = payload.get("transcript_path", "")

    db.init_schema()
    db.upsert_session(session_id, project_path)
    turn_id = db.get_or_create_current_turn(session_id)

    state = _read_state(session_id)
    tool_occurrence = state.get(f"tool_count_{tool_name}", 0)
    parallel_group_id: str | None = None

    if transcript_path:
        transcript = _read_transcript(transcript_path)
        result = _find_context_for_tool(transcript, tool_name, tool_input, tool_occurrence)

        if result is not None:
            llm_meta, msg_idx, n_parallel = result
            llm_key = f"llm_node_{msg_idx}"
            group_key = f"parallel_group_{msg_idx}"

            # Insert LLM Call node once per assistant message (shared by all parallel tools)
            if llm_key not in state:
                state[llm_key] = True
                model = llm_meta.get("model", "")
                tokens_in = llm_meta.get("tokens_in", 0)
                tokens_out = llm_meta.get("tokens_out", 0)
                thinking = llm_meta.get("thinking", "")
                planning = llm_meta.get("planning", "")
                tool_decisions = llm_meta.get("tool_decisions", [])
                started_ms = llm_meta.get("started_ms") or db.now_ms()
                ended_ms = llm_meta.get("ended_ms") or started_ms
                duration = ended_ms - started_ms if ended_ms > started_ms else 0

                # Summary shown on node
                # "aws.claude-sonnet-4.6" → "claude-sonnet-4.6"
                # "claude-sonnet-4.6" → "sonnet-4.6"
                short_model = model
                for prefix in ("aws.", "us.", "eu.", "ap."):
                    if short_model.startswith(prefix):
                        short_model = short_model[len(prefix):]
                if short_model.startswith("claude-"):
                    short_model = short_model[len("claude-"):]
                summary = f"{short_model} · {tokens_in}→{tokens_out} tok"

                # input = reasoning (thinking + planning)
                input_parts = []
                if thinking:
                    input_parts.append(f"[Thinking]\n{thinking}")
                if planning:
                    input_parts.append(f"[Planning]\n{planning}")
                input_detail = "\n\n".join(input_parts) if input_parts else "(no reasoning recorded)"

                # output = what tools Claude decided to call
                output_detail = "\n".join(tool_decisions) if tool_decisions else ""

                with db.connection() as conn:
                    seq_row = conn.execute(
                        "SELECT COALESCE(MAX(seq), -1) + 1 AS next_seq FROM tool_calls WHERE turn_id = ?",
                        (turn_id,)
                    ).fetchone()
                    next_seq = seq_row["next_seq"]
                    conn.execute("""
                        INSERT INTO tool_calls
                            (session_id, turn_id, seq, tool_name, tool_type, node_type,
                             input_summary, input_raw, output_summary, output_raw,
                             llm_meta, status, started_at, ended_at, duration_ms)
                        VALUES (?, ?, ?, 'LLM Call', 'llm', 'llm_call',
                                ?, ?, ?, ?,
                                ?, 'done', ?, ?, ?)
                    """, (session_id, turn_id, next_seq,
                          summary, input_detail,
                          output_detail[:120], output_detail,
                          json.dumps(llm_meta),
                          started_ms, ended_ms, duration))

            # Parallel group
            if n_parallel > 1:
                if group_key not in state:
                    state[group_key] = str(uuid.uuid4())
                parallel_group_id = state[group_key]

    # Insert the tool_call node
    tool_call_id = db.insert_tool_call_pre(
        session_id=session_id,
        turn_id=turn_id,
        tool_name=tool_name,
        input_raw=input_raw,
        parallel_group_id=parallel_group_id,
    )

    state["last_tool_call_id"] = tool_call_id
    state["turn_id"] = turn_id
    state[f"tool_count_{tool_name}"] = tool_occurrence + 1
    _write_state(session_id, state)


def handle_post(payload: dict) -> None:
    from ccviz import db

    session_id = payload.get("session_id", "unknown")
    tool_response = payload.get("tool_response", "")
    output_raw = (
        json.dumps(tool_response, ensure_ascii=False)
        if isinstance(tool_response, dict)
        else str(tool_response)
    )

    state = _read_state(session_id)
    tool_call_id = state.get("last_tool_call_id")
    if tool_call_id is None:
        return

    db.init_schema()
    db.update_tool_call_post(tool_call_id, output_raw, status="done")


def handle_user_prompt(payload: dict) -> None:
    """Called on UserPromptSubmit — creates a new turn for this user message."""
    from ccviz import db

    session_id = payload.get("session_id", "unknown")
    project_path = payload.get("cwd", "")

    # Extract user message text from prompt field
    prompt = payload.get("prompt", "")
    if isinstance(prompt, list):
        # content block array
        texts = [b.get("text", "") for b in prompt if isinstance(b, dict) and b.get("type") == "text"]
        summary = " ".join(texts)[:120]
    else:
        summary = str(prompt)[:120]

    db.init_schema()
    db.upsert_session(session_id, project_path)
    turn_id = db.create_new_turn(session_id, summary)

    # Reset per-turn state (tool counts, parallel groups)
    state = _read_state(session_id)
    new_state = {k: v for k, v in state.items() if k in ("last_tool_call_id",)}
    new_state["turn_id"] = turn_id
    _write_state(session_id, new_state)


def handle_stop(payload: dict) -> None:
    from ccviz import db

    session_id = payload.get("session_id", "unknown")
    transcript_path = payload.get("transcript_path", "")
    db.init_schema()
    db.end_session(session_id)

    # For turns with no tool calls (pure text response), insert a single LLM Call node
    # so the turn isn't empty in the UI
    if transcript_path:
        _backfill_text_only_turns(session_id, transcript_path)

    p = _state_path(session_id)
    if p.exists():
        p.unlink(missing_ok=True)


def _backfill_text_only_turns(session_id: str, transcript_path: str) -> None:
    """Insert LLM Call nodes for turns that had no tool calls (text-only responses)."""
    from ccviz import db

    transcript = _read_transcript(transcript_path)
    turns = db.list_turns(session_id)

    for turn in turns:
        tcs = db.list_tool_calls(turn["id"])
        if tcs:
            continue  # already has nodes

        # Find the last assistant message that has text (no tool_use)
        for raw in reversed(transcript):
            if raw.get("type") != "assistant":
                continue
            msg = raw.get("message", {})
            content = msg.get("content", [])
            if not isinstance(content, list):
                continue
            has_tool = any(b.get("type") == "tool_use" for b in content if isinstance(b, dict))
            if has_tool:
                continue
            texts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
            if not texts:
                continue

            usage = msg.get("usage", {})
            model = msg.get("model", "")
            short_model = model
            for prefix in ("aws.", "us.", "eu.", "ap."):
                if short_model.startswith(prefix):
                    short_model = short_model[len(prefix):]
            if short_model.startswith("claude-"):
                short_model = short_model[len("claude-"):]

            tokens_in = usage.get("input_tokens", 0) + usage.get("cache_read_input_tokens", 0)
            tokens_out = usage.get("output_tokens", 0)
            summary = f"{short_model} · {tokens_in}→{tokens_out} tok"
            response_text = "\n\n".join(t for t in texts if t.strip())

            ts_str = raw.get("timestamp", "")
            ts = db.now_ms()
            if ts_str:
                try:
                    from datetime import datetime
                    dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                    ts = int(dt.timestamp() * 1000)
                except Exception:
                    pass

            llm_meta = {
                "model": model,
                "tokens_in": tokens_in,
                "tokens_out": tokens_out,
                "thinking": "",
                "planning": "",
                "tool_decisions": [],
            }

            with db.connection() as conn:
                conn.execute("""
                    INSERT INTO tool_calls
                        (session_id, turn_id, seq, tool_name, tool_type, node_type,
                         input_summary, input_raw, output_summary, output_raw,
                         llm_meta, status, started_at, ended_at, duration_ms)
                    VALUES (?, ?, 0, 'LLM Call', 'llm', 'llm_call',
                            ?, ?, ?, ?,
                            ?, 'done', ?, ?, 0)
                """, (session_id, turn["id"],
                      summary, "(text-only response — no tool calls)",
                      response_text[:120], response_text,
                      json.dumps(llm_meta), ts, ts))
            break


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python -m ccviz.hooks <pre|post|stop>", file=sys.stderr)
        sys.exit(1)

    phase = sys.argv[1].lower()
    try:
        payload = _read_payload()
        if phase == "user_prompt":
            handle_user_prompt(payload)
        elif phase == "pre":
            handle_pre(payload)
        elif phase == "post":
            handle_post(payload)
        elif phase == "stop":
            handle_stop(payload)
        else:
            print(f"Unknown phase: {phase}", file=sys.stderr)
            sys.exit(1)
    except Exception as e:
        log_path = Path.home() / ".ccviz" / "hooks.log"
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("a") as f:
                import traceback
                f.write(f"[{phase}] {e}\n{traceback.format_exc()}\n")
        except Exception:
            pass


if __name__ == "__main__":
    main()
