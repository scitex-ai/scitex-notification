"""Tests for the agent-notice Python API, CLI and MCP tool."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from scitex_notification._agent_notices import (
    build_agent_notice,
    deliver_agent_notice,
)
from scitex_notification._local_config import load_agent_update_config
from scitex_notification._mcp.handlers import send_agent_update_handler

ENV_NAMES = (
    "SCITEX_DIR",
    "SCITEX_NOTIFICATION_CONFIG",
    "SCITEX_NOTIFICATION_AGENT_UPDATE_AGENT",
    "SCITEX_NOTIFICATION_AGENT_UPDATE_SEND_SCRIPT",
)


@pytest.fixture
def clean_env():
    """Keep the suite's notification env isolated without mocks."""
    saved = {name: os.environ.pop(name, None) for name in ENV_NAMES}
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is not None:
                os.environ[name] = value


SEEN: list[tuple[list[str], dict]] = []


def _client_result(argv):
    notice_file = Path(argv[argv.index("--notice-file") + 1])
    SEEN.clear()
    SEEN.append((argv, json.loads(notice_file.read_text())))
    payload = {"status": "dry_run", "recipients": {}, "receipt": None}
    return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")


def _fake_client(tmp_path: Path, payload: dict | None = None) -> Path:
    client = tmp_path / "send.sh"
    body = json.dumps(
        payload or {"status": "dry_run", "recipients": {}, "receipt": None}
    )
    client.write_text(f"#!/bin/sh\nprintf '%s\\n' '{body}'\n")
    client.chmod(0o700)
    return client


def test_build_agent_notice_infers_kind():
    # Arrange
    question = {"text": "PR?", "options": ["yes", "wait"], "recommend": "yes"}
    # Act
    kinds = (
        build_agent_notice(title="n", agent="w1", questions=[question])["kind"],
        build_agent_notice(title="d", agent="w1", done=["x"])["kind"],
        build_agent_notice(title="f", agent="w1", done=["x"], kind="FYI")["kind"],
    )
    # Assert
    assert kinds == ("NEEDS-YOU", "DONE", "FYI")


@pytest.mark.parametrize("kind", ["AWAITING-OPERATOR", "AWAITING-CLIENT"])
def test_deliver_accepts_awaiting_kind(tmp_path, kind):
    # Arrange
    SEEN.clear()
    client = _fake_client(tmp_path)
    data = build_agent_notice(title="wait", agent="w1", done=["draft ready"], kind=kind)
    # Act
    result = deliver_agent_notice(
        data,
        event_id="agent:wait:1",
        send_script=client,
        out=tmp_path / "n.json",
        dry_run=True,
        runner=_client_result,
    )
    # Assert
    assert result["subject"] == f"[SciTeX-w1] {kind}: wait"


def test_build_agent_notice_rejects_empty_question():
    # Arrange
    bad = [{"options": ["a", "b"]}]
    # Act
    try:
        build_agent_notice(title="x", agent="w1", questions=bad)
        error = ""
    except ValueError as exc:
        error = str(exc)
    # Assert
    assert "text field" in error


def test_deliver_passes_identity_event_and_dry_run(tmp_path):
    # Arrange
    SEEN.clear()
    client = _fake_client(tmp_path)
    data = build_agent_notice(title="check", agent="w1", done=["x"])
    # Act
    deliver_agent_notice(
        data,
        event_id="agent:check:1",
        send_script=client,
        out=tmp_path / "n.json",
        dry_run=True,
        runner=_client_result,
    )
    # Assert
    argv, notice = SEEN[0]
    assert (
        argv[0],
        argv[argv.index("--agent") + 1],
        argv[argv.index("--event-id") + 1],
        "--dry-run" in argv,
        notice["kind"],
    ) == (
        str(client),
        "w1",
        "agent:check:1",
        True,
        "DONE",
    )


def test_deliver_returns_client_status(tmp_path):
    # Arrange
    data = build_agent_notice(title="check", agent="w1", done=["x"])
    # Act
    result = deliver_agent_notice(
        data,
        event_id="agent:2",
        send_script=_fake_client(tmp_path),
        dry_run=True,
        runner=_client_result,
    )
    # Assert
    assert (result["success"], result["status"]) == (True, "dry_run")


def test_deliver_requires_event_id():
    # Arrange
    data = build_agent_notice(title="x", agent="w1", done=["x"])
    # Act
    try:
        deliver_agent_notice(data, event_id="")
        error = ""
    except ValueError as exc:
        error = str(exc)
    # Assert
    assert "event_id" in error


def test_cli_send_agent_update_dry_run(tmp_path):
    # Arrange
    from click.testing import CliRunner

    from scitex_notification._cli._main import cli

    client = _fake_client(tmp_path)
    args = [
        "send-agent-update",
        "--title",
        "cli check",
        "--agent",
        "w1",
        "--done",
        "cli works",
        "--event-id",
        "cli:check:1",
        "--send-script",
        str(client),
        "--dry-run",
    ]
    # Act
    result = CliRunner().invoke(cli, args)
    # Assert
    assert json.loads(result.output)["status"] == "dry_run"


def test_mcp_tool_is_registered():
    # Arrange
    from scitex_notification._mcp.tool_schemas import get_tool_schemas

    # Act
    names = [tool.name for tool in get_tool_schemas()]
    # Assert
    assert "notification_send_agent_update" in names


def test_mcp_handler_defaults_to_dry_run(clean_env, tmp_path):
    # Arrange
    client = _fake_client(tmp_path)
    os.environ["SCITEX_NOTIFICATION_AGENT_UPDATE_SEND_SCRIPT"] = str(client)
    # Act
    result = asyncio.run(
        send_agent_update_handler(title="mcp check", agent="w1", done=["mcp works"])
    )
    # Assert
    assert result["status"] == "dry_run"


def test_mcp_handler_refuses_real_send_without_event_id():
    # Arrange
    payload = {"title": "x", "agent": "w1", "dry_run": False}
    # Act
    result = asyncio.run(send_agent_update_handler(**payload))
    # Assert
    assert result == {"success": False, "error": "event_id is required for a real send"}


def test_local_config_precedence(tmp_path, clean_env):
    # Arrange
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
    os.environ["SCITEX_DIR"] = str(user_root)
    # Act
    config = load_agent_update_config(project_root=project)
    # Assert
    assert (config.agent, config.host, config.event_prefix) == (
        "from-project",
        "user-host",
        "prj",
    )


def test_config_env_override(tmp_path, clean_env):
    # Arrange
    explicit = tmp_path / "explicit.yaml"
    explicit.write_text("notification:\n  agent_update:\n    agent: from-file\n")
    os.environ["SCITEX_NOTIFICATION_AGENT_UPDATE_AGENT"] = "from-env"
    # Act
    config = load_agent_update_config(explicit, project_root=tmp_path)
    # Assert
    assert config.agent == "from-env"


def test_config_supplies_agent_to_the_api(tmp_path, clean_env):
    # Arrange
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        "notification:\n  agent_update:\n    agent: configured-agent\n"
    )
    config = load_agent_update_config(config_file)
    # Act
    data = build_agent_notice(title="from config", done=["works"], config=config)
    # Assert
    assert data["meta"]["agent"] == "configured-agent"



def test_native_smtp_profile_dry_run(clean_env, tmp_path):
    # Arrange
    prefix = "SCITEX_NOTIFICATION_PROFILE_NATIVE_TEST_"
    env = {
        "SCITEX_DIR": str(tmp_path),
        "SCITEX_NOTIFICATION_AGENT_UPDATE_SMTP_PROFILE": "native-test",
        prefix + "FROM": "sender@example.org",
        prefix + "TO": "operator@example.org",
        prefix + "SMTP_HOST": "invalid.invalid",
    }
    old = {name: os.environ.get(name) for name in env}
    os.environ.update(env)
    # Act
    try:
        config = load_agent_update_config(project_root=tmp_path)
        data = build_agent_notice(title="Review", agent="worker", done=["Checked"])
        result = deliver_agent_notice(data, event_id="review:1", config=config)
        repeated = deliver_agent_notice(data, event_id="review:1", config=config)
    finally:
        for name, value in old.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
    # Assert
    assert (
        result["status"],
        result["recipients"],
        result["message_id"] == repeated["message_id"],
        result["notice_file"],
    ) == ("dry_run", {"operator@example.org": {"status": "dry_run"}}, True, None)
