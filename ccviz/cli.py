"""ccviz CLI — start / stop / status / uninstall."""

import json
import os
import signal
import subprocess
import sys
import webbrowser
from pathlib import Path

import click

from ccviz import db

# ── Constants ─────────────────────────────────────────────────────────────────

DEFAULT_PORT = 7842
CCVIZ_DIR = Path.home() / ".ccviz"
PID_FILE = CCVIZ_DIR / "server.pid"
CLAUDE_SETTINGS = Path.home() / ".claude" / "settings.json"

HOOK_MARKER = "ccviz"  # used to identify our hooks for idempotent inject/remove

def _make_hook_entry(phase: str) -> dict:
    return {
        "label": HOOK_MARKER,
        "hooks": [
            {"type": "command", "command": f"{sys.executable} -m ccviz.hooks {phase}"}
        ],
    }

HOOKS_TO_INJECT = {
    "UserPromptSubmit": _make_hook_entry("user_prompt"),
    "PreToolUse": _make_hook_entry("pre"),
    "PostToolUse": _make_hook_entry("post"),
    "Stop": _make_hook_entry("stop"),
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _ensure_dir():
    CCVIZ_DIR.mkdir(parents=True, exist_ok=True)


def _read_settings() -> dict:
    if not CLAUDE_SETTINGS.exists():
        return {}
    try:
        return json.loads(CLAUDE_SETTINGS.read_text())
    except Exception:
        return {}


def _write_settings(data: dict) -> None:
    CLAUDE_SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    CLAUDE_SETTINGS.write_text(json.dumps(data, indent=2))


def _inject_hooks() -> bool:
    """Add ccviz hooks to ~/.claude/settings.json. Idempotent. Returns True if changed."""
    settings = _read_settings()
    hooks = settings.setdefault("hooks", {})
    changed = False

    for event, hook_entry in HOOKS_TO_INJECT.items():
        entries = hooks.setdefault(event, [])
        # Check if our hook is already present (by label marker)
        already = any(
            isinstance(e, dict) and e.get("label") == HOOK_MARKER
            for e in entries
        )
        if not already:
            entries.append(hook_entry)
            changed = True

    if changed:
        _write_settings(settings)
    return changed


def _remove_hooks() -> bool:
    """Remove ccviz hooks from ~/.claude/settings.json. Returns True if changed."""
    if not CLAUDE_SETTINGS.exists():
        return False
    settings = _read_settings()
    hooks = settings.get("hooks", {})
    changed = False

    for event in list(HOOKS_TO_INJECT.keys()):
        entries = hooks.get(event, [])
        filtered = [
            e for e in entries
            if not (isinstance(e, dict) and e.get("label") == HOOK_MARKER)
        ]
        if len(filtered) != len(entries):
            hooks[event] = filtered
            changed = True
            # Clean up empty lists
            if not hooks[event]:
                del hooks[event]

    if not hooks:
        settings.pop("hooks", None)

    if changed:
        _write_settings(settings)
    return changed


def _read_pid() -> int | None:
    if PID_FILE.exists():
        try:
            return int(PID_FILE.read_text().strip())
        except Exception:
            return None
    return None


def _server_running(pid: int | None) -> bool:
    if pid is None:
        return False
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def _stop_server(pid: int) -> bool:
    try:
        os.kill(pid, signal.SIGTERM)
        PID_FILE.unlink(missing_ok=True)
        return True
    except Exception:
        return False


# ── CLI ───────────────────────────────────────────────────────────────────────

@click.group()
def cli():
    """ccviz — real-time workflow visualization for Claude Code."""
    pass


@cli.command()
@click.option("--port", default=DEFAULT_PORT, show_default=True, help="Port to listen on")
@click.option("--no-open", is_flag=True, default=False, help="Don't open browser automatically")
def start(port: int, no_open: bool):
    """Inject hooks, start the web server, open the browser."""
    _ensure_dir()

    # 1. Inject hooks
    changed = _inject_hooks()
    if changed:
        click.echo(f"✓ Hooks injected into {CLAUDE_SETTINGS}")
    else:
        click.echo(f"✓ Hooks already active in {CLAUDE_SETTINGS}")

    # 2. Check if already running
    pid = _read_pid()
    if _server_running(pid):
        click.echo(f"✓ Server already running (pid {pid}) at http://localhost:{port}")
        if not no_open:
            webbrowser.open(f"http://localhost:{port}")
        return

    # 3. Init DB schema
    db.init_schema()

    # 4. Start server as background process
    proc = subprocess.Popen(
        [
            sys.executable, "-m", "uvicorn",
            "ccviz.server:app",
            "--host", "127.0.0.1",
            "--port", str(port),
            "--log-level", "warning",
        ],
        stdout=subprocess.DEVNULL,
        stderr=open(CCVIZ_DIR / "server.log", "a"),
        start_new_session=True,
    )
    PID_FILE.write_text(str(proc.pid))

    # 5. Wait briefly for server to be ready
    import time
    import urllib.request
    url = f"http://localhost:{port}/api/sessions"
    for _ in range(20):
        time.sleep(0.3)
        try:
            urllib.request.urlopen(url, timeout=1)
            break
        except Exception:
            pass

    click.echo(f"✓ Server started (pid {proc.pid}) at http://localhost:{port}")
    click.echo(f"  Logs: {CCVIZ_DIR / 'server.log'}")

    if not no_open:
        webbrowser.open(f"http://localhost:{port}")


@cli.command()
def stop():
    """Stop the ccviz server (hooks remain active)."""
    pid = _read_pid()
    if not _server_running(pid):
        click.echo("Server is not running.")
        PID_FILE.unlink(missing_ok=True)
        return
    if _stop_server(pid):
        click.echo(f"✓ Server stopped (pid {pid})")
    else:
        click.echo(f"Failed to stop server (pid {pid})", err=True)
        sys.exit(1)


@cli.command()
def status():
    """Show server status, hook status, and DB info."""
    pid = _read_pid()
    running = _server_running(pid)

    click.echo("── ccviz status ─────────────────────────")
    if running:
        click.echo(f"  server  : running (pid {pid}, port {DEFAULT_PORT})")
    else:
        click.echo("  server  : stopped")

    settings = _read_settings()
    hooks_active = any(
        isinstance(e, dict) and e.get("label") == HOOK_MARKER
        for event in HOOKS_TO_INJECT
        for e in settings.get("hooks", {}).get(event, [])
    )
    click.echo(f"  hooks   : {'active' if hooks_active else 'not injected'}")
    click.echo(f"  settings: {CLAUDE_SETTINGS}")

    db_path = db.get_db_path()
    if db_path.exists():
        size_kb = db_path.stat().st_size // 1024
        try:
            db.init_schema()
            sessions = db.list_sessions(limit=9999)
            click.echo(f"  db      : {db_path} ({size_kb} KB, {len(sessions)} sessions)")
        except Exception:
            click.echo(f"  db      : {db_path} ({size_kb} KB)")
    else:
        click.echo(f"  db      : not created yet")
    click.echo("─────────────────────────────────────────")


@cli.command()
def uninstall():
    """Remove hooks from settings.json and stop the server. Data is preserved."""
    # Stop server
    pid = _read_pid()
    if _server_running(pid):
        _stop_server(pid)
        click.echo(f"✓ Server stopped")

    # Remove hooks
    changed = _remove_hooks()
    if changed:
        click.echo(f"✓ Hooks removed from {CLAUDE_SETTINGS}")
    else:
        click.echo("  No ccviz hooks found in settings.json")

    db_path = db.get_db_path()
    click.echo(f"\nData preserved at: {db_path}")
    click.echo("Run 'rm -rf ~/.ccviz' to delete all data.")


if __name__ == "__main__":
    cli()
