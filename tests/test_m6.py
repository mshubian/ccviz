"""M6 smoke test — CLI hook inject/remove logic."""

import json
import pytest
from pathlib import Path
from unittest import mock


@pytest.fixture()
def fake_settings(tmp_path, monkeypatch):
    settings_file = tmp_path / "settings.json"
    monkeypatch.setattr("ccviz.cli.CLAUDE_SETTINGS", settings_file)
    monkeypatch.setattr("ccviz.cli.CCVIZ_DIR", tmp_path)
    monkeypatch.setattr("ccviz.cli.PID_FILE", tmp_path / "server.pid")
    return settings_file


def test_inject_hooks_creates_file(fake_settings):
    from ccviz.cli import _inject_hooks
    changed = _inject_hooks()
    assert changed is True
    assert fake_settings.exists()
    data = json.loads(fake_settings.read_text())
    assert "hooks" in data
    assert "PreToolUse" in data["hooks"]


def test_inject_hooks_idempotent(fake_settings):
    from ccviz.cli import _inject_hooks
    _inject_hooks()
    changed = _inject_hooks()
    assert changed is False  # second call should be no-op


def test_remove_hooks(fake_settings):
    from ccviz.cli import _inject_hooks, _remove_hooks
    _inject_hooks()
    changed = _remove_hooks()
    assert changed is True
    data = json.loads(fake_settings.read_text())
    assert "hooks" not in data


def test_inject_preserves_existing_hooks(fake_settings):
    fake_settings.write_text(json.dumps({
        "hooks": {
            "PreToolUse": [{"command": "echo existing"}]
        }
    }))
    from ccviz.cli import _inject_hooks
    _inject_hooks()
    data = json.loads(fake_settings.read_text())
    pre_hooks = data["hooks"]["PreToolUse"]
    assert len(pre_hooks) == 2
    # new ccviz entry uses nested hooks format; existing entry uses flat command
    labels = [h.get("label") for h in pre_hooks]
    commands_flat = [h.get("command", "") for h in pre_hooks]
    assert "ccviz" in labels
    assert any("existing" in c for c in commands_flat)


def test_remove_preserves_other_hooks(fake_settings):
    from ccviz.cli import _inject_hooks, _remove_hooks
    fake_settings.write_text(json.dumps({
        "hooks": {
            "PreToolUse": [{"command": "echo other"}]
        }
    }))
    _inject_hooks()
    _remove_hooks()
    data = json.loads(fake_settings.read_text())
    pre_hooks = data["hooks"]["PreToolUse"]
    assert len(pre_hooks) == 1
    assert pre_hooks[0]["command"] == "echo other"
