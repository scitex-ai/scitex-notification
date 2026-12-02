"""`scitex-notification drafts put|list` against the loopback server."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from scitex_notification._cli._main import cli


@pytest.fixture
def env(mailbox, tmp_path):
    host, port, state = mailbox
    variables = {
        "SCITEX_NOTIFICATION_DRAFTS_USER": "owner@example.org",
        "SCITEX_NOTIFICATION_DRAFTS_PASSWORD": "pw",
        "SCITEX_NOTIFICATION_DRAFTS_IMAP_HOST": host,
        "SCITEX_NOTIFICATION_DRAFTS_IMAP_PORT": str(port),
        "SCITEX_NOTIFICATION_DRAFTS_IMAP_TLS": "0",
        "SCITEX_NOTIFICATION_DRAFTS_LOG": str(tmp_path / "log" / "drafts.jsonl"),
    }
    body = tmp_path / "body.txt"
    body.write_text("Thanks, I will reply soon.\n", encoding="utf-8")
    return variables, body, state


def _put(variables, body, *extra):
    args = ["drafts", "put", "--to", "alice@example.org", "--subject", "Re: hi"]
    args += ["--body-file", str(body), *extra]
    return CliRunner().invoke(cli, args, env=variables)


def test_cli_put_places_one_draft(env):
    # Arrange
    variables, body, state = env
    # Act
    _put(variables, body, "--draft-id", "cli-1")
    # Assert
    assert len(state.folders["Drafts"]) == 1


def test_cli_put_reports_the_uid(env):
    # Arrange
    variables, body, state = env
    # Act
    result = _put(variables, body, "--draft-id", "cli-1")
    # Assert
    assert json.loads(result.output)["placed"]["uid"] == state.folders["Drafts"][0].uid


def test_cli_put_never_prints_the_password(env):
    # Arrange
    variables, body, state = env
    variables["SCITEX_NOTIFICATION_DRAFTS_PASSWORD"] = "unique-secret-value"
    # Act
    result = _put(variables, body)
    # Assert
    assert "unique-secret-value" not in result.output


def test_cli_put_dry_run_does_not_connect(env):
    # Arrange
    variables, body, state = env
    del variables["SCITEX_NOTIFICATION_DRAFTS_PASSWORD"]
    # Act
    result = _put(variables, body, "--dry-run")
    # Assert
    assert (result.exit_code, state.commands) == (0, [])


def test_cli_put_duplicate_draft_id_exits_2(env):
    # Arrange
    variables, body, state = env
    _put(variables, body, "--draft-id", "dup")
    # Act
    result = _put(variables, body, "--draft-id", "dup")
    # Assert
    assert result.exit_code == 2


def test_cli_put_without_configuration_exits_2(env):
    # Arrange
    variables, body, state = env
    variables["SCITEX_NOTIFICATION_DRAFTS_IMAP_HOST"] = ""
    # Act
    result = _put(variables, body)
    # Assert
    assert result.exit_code == 2


def test_cli_list_shows_placed_drafts(env):
    # Arrange
    variables, body, state = env
    _put(variables, body, "--draft-id", "one")
    # Act
    result = CliRunner().invoke(cli, ["drafts", "list", "--json"], env=variables)
    # Assert
    assert [d["draft_id"] for d in json.loads(result.output)["drafts"]] == ["one"]


# EOF
