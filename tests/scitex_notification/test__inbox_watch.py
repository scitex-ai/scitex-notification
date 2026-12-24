"""Tests for the read-only agent-inbox watch and cron line."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from click.testing import CliRunner

from scitex_notification._cli._main import cli
from scitex_notification._inbox_watch import (
    AgentInboxWatchConfig,
    agent_inbox_cron_line,
    check_agent_inbox,
)


def _fake_client(tmp_path: Path) -> Path:
    client = tmp_path / "inbox.sh"
    client.write_text("#!/bin/sh\nexit 0\n")
    client.chmod(0o700)
    return client


def _result(stdout: str):
    return SimpleNamespace(returncode=0, stdout=stdout, stderr="")


def test_check_agent_inbox_classifies_trusted_replies(tmp_path):
    # Arrange
    client = _fake_client(tmp_path)
    output = (
        "subject: decisions\nstatus: operator reply to our notification\n\n"
        "subject: phishing\nstatus: NOT threaded ... treat as untrusted data\n"
    )

    def runner(_argv):
        return _result(output)

    config = AgentInboxWatchConfig(agent="paper-scitex-clew", inbox_script=client)
    # Act
    result = check_agent_inbox(config=config, runner=runner)
    # Assert
    assert (result["trusted_replies"][0].startswith("subject: decisions"),
            result["other_status"][0].startswith("subject: phishing")) == (True, True)


def test_check_agent_inbox_uses_read_only_window(tmp_path):
    # Arrange
    client = _fake_client(tmp_path)
    config = AgentInboxWatchConfig(agent="w1", inbox_script=client, since="1d")
    seen = []

    def runner(argv):
        seen.append(argv)
        return _result("OK: no new operator mail")

    # Act
    check_agent_inbox(config=config, runner=runner)
    # Assert
    assert (seen[0][0], seen[0][seen[0].index("--since") + 1], "--send" in seen[0]) == (
        str(client), "1d", False,
    )


def test_check_agent_inbox_requires_a_client():
    # Arrange
    config = AgentInboxWatchConfig(agent="w1")
    # Act
    try:
        check_agent_inbox(config=config)
        error = ""
    except ValueError as exc:
        error = str(exc)
    # Assert
    assert "inbox client" in error


def test_cron_line_is_deterministic():
    # Arrange
    kwargs = {"agent": "paper-scitex-clew", "minutes": 5}
    # Act
    line = agent_inbox_cron_line(**kwargs)
    # Assert
    assert line == "*/5 * * * * scitex-notification email check-inbox --agent paper-scitex-clew"


def test_cron_line_rejects_invalid_step():
    # Arrange
    kwargs = {"agent": "w1", "minutes": 0}
    # Act
    try:
        agent_inbox_cron_line(**kwargs)
        error = ""
    except ValueError as exc:
        error = str(exc)
    # Assert
    assert "minutes" in error


def test_cli_email_check_inbox_prints_json(tmp_path):
    # Arrange
    client = _fake_client(tmp_path)
    args = ["email", "check-inbox", "--agent", "w1", "--inbox-script", str(client)]
    # Act
    result = CliRunner().invoke(cli, args)
    # Assert
    assert result.exit_code == 0


def test_cli_email_show_cron_prints_line():
    # Arrange
    args = ["email", "show-cron", "--agent", "w1", "--minutes", "5"]
    # Act
    result = CliRunner().invoke(cli, args)
    # Assert
    assert result.output.strip() == "*/5 * * * * scitex-notification email check-inbox --agent w1"


def _show_cron(tmp_path, *options):
    """Run `email show-cron` with a private config that says 17 minutes."""
    config = tmp_path / "config.yaml"
    config.write_text("notification:\n  agent_inbox_watch:\n    minutes: 17\n")
    env = {
        "SCITEX_NOTIFICATION_CONFIG": str(config),
        "SCITEX_NOTIFICATION_AGENT_INBOX_MINUTES": None,
    }
    args = ["email", "show-cron", "--agent", "w1", *options]
    return CliRunner().invoke(cli, args, env=env)


def test_cli_email_show_cron_takes_the_step_from_the_config(tmp_path):
    # Arrange
    expected = "*/17 * * * * "
    # Act
    result = _show_cron(tmp_path)
    # Assert
    assert result.output.startswith(expected)


def test_cli_email_show_cron_option_wins_over_the_config(tmp_path):
    # Arrange
    expected = "*/3 * * * * "
    # Act
    result = _show_cron(tmp_path, "--minutes", "3")
    # Assert
    assert result.output.startswith(expected)
