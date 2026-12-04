"""`scitex-notification email <read-only mailbox command>` wiring and refusals."""

from __future__ import annotations

import json
import os

import pytest
from click.testing import CliRunner

from scitex_notification._cli._main import cli

_KEYS = ["SCITEX_NOTIFICATION_CONFIG", "SCITEX_DIR"] + [
    "SCITEX_NOTIFICATION_MAIL_" + n
    for n in ("USER", "IMAP_HOST", "PASSWORD", "PASSWORD_COMMAND", "ACCOUNT")
]


@pytest.fixture
def unconfigured(tmp_path):
    """A real, empty config file and no mail env vars; restored afterwards."""
    path = tmp_path / "config.yaml"
    path.write_text("notification: {}\n")
    saved = {k: os.environ.get(k) for k in _KEYS}
    for key in _KEYS:
        os.environ.pop(key, None)
    os.environ["SCITEX_NOTIFICATION_CONFIG"] = str(path)
    os.environ["SCITEX_DIR"] = str(tmp_path)
    yield tmp_path
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


@pytest.mark.parametrize(
    "command",
    ["list-folders", "search", "read", "save-attachments", "check-sent", "list-drafts"],
)
def test_mailbox_commands_are_mounted_under_email(command):
    # Arrange
    runner = CliRunner()
    # Act
    result = runner.invoke(cli, ["email", command, "--help"])
    # Assert
    assert result.exit_code == 0


def test_unconfigured_account_is_refused_with_exit_2_and_json(unconfigured):
    # Arrange
    runner = CliRunner()
    # Act
    result = runner.invoke(cli, ["email", "list-folders"])
    # Assert
    assert (result.exit_code, json.loads(result.output)["success"]) == (2, False)


def test_unconfigured_error_names_the_missing_settings(unconfigured):
    # Arrange
    runner = CliRunner()
    # Act
    result = runner.invoke(cli, ["email", "search", "--days", "1"])
    # Assert
    assert "mail account not configured" in json.loads(result.output)["error"]
