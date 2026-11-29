"""Tests for the agent-update Python API, CLI and MCP tool."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from scitex_notification._agent_update import (
    build_agent_notice,
    deliver_agent_notice,
)
from scitex_notification._mcp.handlers import send_agent_update_handler

CLIENT_CALLS: list[tuple[list[str], dict]] = []


def _client_result(command, **kwargs):
    """Hand-rolled client seam: record argv, return a client-shaped result."""
    notice_path = Path(command[command.index("--notice-file") + 1])
    notice = json.loads(notice_path.read_text())
    CLIENT_CALLS.append((command, notice))
    return type(
        "Result",
        (),
        {
            "returncode": 0,
            "stdout": json.dumps(
                {"status": "dry_run", "recipients": ["a@x", "b@x"], "receipt": None}
            ),
            "stderr": "",
        },
    )()




def _fake_client(tmp_path):
    client = tmp_path / "send.sh"
    client.write_text("#!/bin/sh\nexit 0\n")
    return client


def test_build_agent_notice_infers_kind_and_metadata():
    # Arrange / Act
    needs = build_agent_notice(
        title="two decisions",
        agent="paper-scitex-clew",
        questions=[{"text": "PR?", "options": ["yes", "wait"], "recommend": "yes"}],
        done=["tests green"],
        host="compute-02",
        refs=["e316b21"],
    )
    done = build_agent_notice(title="done", agent="w1", done=["x"])
    fyi = build_agent_notice(title="fyi", agent="w1")
    # Assert
    assert [needs["kind"], done["kind"], fyi["kind"]] == ["NEEDS-YOU", "DONE", "FYI"]
    assert needs["meta"] == {
        "agent": "paper-scitex-clew",
        "host": "compute-02",
        "refs": ["e316b21"],
    }


def test_build_agent_notice_rejects_empty_question():
    # Arrange / Act / Assert
    with pytest.raises(ValueError, match="text field"):
        build_agent_notice(title="x", agent="w1", questions=[{"options": ["a", "b"]}])


def test_deliver_validates_and_calls_client(tmp_path, monkeypatch):
    # Arrange
    CLIENT_CALLS.clear()
    client = _fake_client(tmp_path)
    monkeypatch.setattr("scitex_notification._agent_update.subprocess.run", _client_result)
    data = build_agent_notice(title="check", agent="w1", done=["x"])
    # Act
    result = deliver_agent_notice(
        data,
        event_id="agent:check:1",
        send_script=client,
        out=tmp_path / "n.json",
        dry_run=True,
    )
    # Assert
    command, notice = CLIENT_CALLS[0]
    assert command[0] == str(client)
    assert command[command.index("--agent") + 1] == "w1"
    assert command[command.index("--event-id") + 1] == "agent:check:1"
    assert "--dry-run" in command
    assert notice["kind"] == "DONE"
    assert result["success"] is True and result["status"] == "dry_run"
    assert result["subject"] == "[SciTeX][w1] DONE: check"
    assert (tmp_path / "n.json").stat().st_mode & 0o777 == 0o600


def test_deliver_requires_event_id_and_existing_client(tmp_path):
    # Arrange / Act / Assert
    data = build_agent_notice(title="x", agent="w1")
    with pytest.raises(ValueError, match="event_id"):
        deliver_agent_notice(data, event_id="")
    with pytest.raises(FileNotFoundError, match="not installed"):
        deliver_agent_notice(data, event_id="e", send_script=tmp_path / "absent.sh")


def test_cli_send_agent_update_dry_run(tmp_path, monkeypatch):
    # Arrange
    from click.testing import CliRunner

    from scitex_notification._cli._main import cli

    CLIENT_CALLS.clear()
    client = _fake_client(tmp_path)
    monkeypatch.setattr("scitex_notification._agent_update.subprocess.run", _client_result)
    args = [
        "send-agent-update",
        "--title", "cli check",
        "--agent", "w1",
        "--done", "cli works",
        "--event-id", "cli:check:1",
        "--send-script", str(client),
        "--dry-run",
    ]
    # Act
    result = CliRunner().invoke(cli, args)
    # Assert
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["status"] == "dry_run"
    assert payload["subject"] == "[SciTeX][w1] DONE: cli check"


def test_mcp_tool_dry_run_is_safe_by_default(tmp_path, monkeypatch):
    # Arrange
    from scitex_notification._mcp.tool_schemas import get_tool_schemas

    CLIENT_CALLS.clear()
    client = _fake_client(tmp_path)
    monkeypatch.setenv("SCITEX_NOTIFICATION_AGENT_UPDATE_SEND_SCRIPT", str(client))
    monkeypatch.setattr("scitex_notification._agent_update.subprocess.run", _client_result)
    names = [tool.name for tool in get_tool_schemas()]
    assert "notification_send_agent_update" in names
    # Act
    result = asyncio.run(
        send_agent_update_handler(title="mcp check", agent="w1", done=["mcp works"])
    )
    # Assert
    assert result["success"] is True and result["status"] == "dry_run"
    assert "--dry-run" in CLIENT_CALLS[0][0]


def test_mcp_handler_refuses_real_send_without_event_id():
    # Arrange / Act
    result = asyncio.run(send_agent_update_handler(title="x", agent="w1", dry_run=False))
    # Assert
    assert result == {"success": False, "error": "event_id is required for a real send"}


def test_local_config_precedence_and_env_override(tmp_path, monkeypatch):
    # Arrange: user scope, project scope and an explicit file, all in config.yaml
    from scitex_notification._agent_update_config import load_agent_update_config

    user_root = tmp_path / "user-scope"
    project = tmp_path / "project"
    (user_root / "notification").mkdir(parents=True)
    (project / ".scitex" / "notification").mkdir(parents=True)
    (user_root / "notification" / "config.yaml").write_text(
        "notification:\n  agent_update:\n    agent: from-user\n    host: user-host\n"
    )
    (project / ".scitex" / "notification" / "config.yaml").write_text(
        "notification:\n  agent_update:\n    agent: from-project\n    event_prefix: prj\n"
    )
    explicit = tmp_path / "explicit.yaml"
    explicit.write_text("notification:\n  agent_update:\n    agent: from-explicit\n")
    monkeypatch.setenv("SCITEX_DIR", str(user_root))
    monkeypatch.delenv("SCITEX_NOTIFICATION_CONFIG", raising=False)
    monkeypatch.delenv("SCITEX_NOTIFICATION_AGENT_UPDATE_AGENT", raising=False)
    # Act
    project_cfg = load_agent_update_config(project_root=project)
    explicit_cfg = load_agent_update_config(explicit, project_root=project)
    monkeypatch.setenv("SCITEX_NOTIFICATION_AGENT_UPDATE_AGENT", "from-env")
    env_cfg = load_agent_update_config(explicit, project_root=project)
    # Assert
    assert (project_cfg.agent, project_cfg.host, project_cfg.event_prefix) == (
        "from-project", "user-host", "prj"
    )
    assert explicit_cfg.agent == "from-explicit"
    assert env_cfg.agent == "from-env"
    assert env_cfg.dry_run is True


def test_config_supplies_agent_to_the_api(tmp_path, monkeypatch):
    # Arrange
    from scitex_notification._agent_update_config import load_agent_update_config

    config_file = tmp_path / "config.yaml"
    config_file.write_text("notification:\n  agent_update:\n    agent: configured-agent\n")
    config = load_agent_update_config(config_file)
    # Act
    data = build_agent_notice(title="from config", done=["works"], config=config)
    # Assert
    assert data["meta"]["agent"] == "configured-agent"
    assert data["kind"] == "DONE"
