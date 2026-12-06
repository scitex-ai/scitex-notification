"""`scitex-notification notices show-config|list-folders|move` on the loopback server."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from scitex_notification._cli._main import cli
from tests.scitex_notification._notice_filing.conftest import (  # noqa: F401
    OWNER,
    PARENT,
    SENDER,
    imap_server,
    seed,
)

KNOB = """
notification:
  notice_filing:
    enabled: true
    default_folder: scitex ecosystem
    agents: {kkj: kkj, affairs: affairs}
"""


@pytest.fixture
def env(imap_server, tmp_path):  # noqa: F811
    host, port, state = imap_server
    seed(state)
    # The loopback notices arrived on 2026-12-06; no backlog bound in the CLI tests.
    knob = tmp_path / "scitex" / "notification" / "config.yaml"
    knob.parent.mkdir(parents=True)
    knob.write_text(KNOB + "    backlog_days: 0\n", encoding="utf-8")
    variables = {
        "SCITEX_DIR": str(tmp_path / "scitex"),
        "SCITEX_NOTIFICATION_CONFIG": "",
        "SCITEX_NOTIFICATION_FILING_USER": OWNER,
        "SCITEX_NOTIFICATION_FILING_PASSWORD": "unique-secret-value",
        "SCITEX_NOTIFICATION_FILING_IMAP_HOST": host,
        "SCITEX_NOTIFICATION_FILING_IMAP_PORT": str(port),
        "SCITEX_NOTIFICATION_FILING_IMAP_TLS": "0",
        "SCITEX_NOTIFICATION_FILING_PARENT": PARENT,
        "SCITEX_NOTIFICATION_FILING_SENDER": SENDER,
        "SCITEX_NOTIFICATION_FILING_LOG": str(tmp_path / "log" / "filing.jsonl"),
    }
    return variables, state, knob


def _invoke(variables, *args):
    return CliRunner().invoke(cli, ["notices", *args], env=variables)


def test_cli_move_without_yes_moves_nothing(env):
    # Arrange
    variables, state, _ = env
    # Act
    _invoke(variables, "move")
    # Assert
    assert state.uids("INBOX") == [1, 2, 3, 4, 5, 6]


def test_cli_move_yes_moves_the_notices(env):
    # Arrange
    variables, state, _ = env
    # Act
    _invoke(variables, "move", "--yes")
    # Assert
    assert state.uids("INBOX") == [4, 5, 6]


def test_cli_move_dry_run_wins_over_yes(env):
    # Arrange
    variables, state, _ = env
    # Act
    _invoke(variables, "move", "--yes", "--dry-run")
    # Assert
    assert state.uids("INBOX") == [1, 2, 3, 4, 5, 6]


def test_cli_move_json_reports_what_moved(env):
    # Arrange
    variables, state, _ = env
    # Act
    result = _invoke(variables, "move", "--yes", "--json")
    # Assert
    assert [m["folder"] for m in json.loads(result.output)["moved"]] == [
        "kkj",
        "affairs",
        "scitex ecosystem",
    ]


def test_cli_move_never_prints_the_password(env):
    # Arrange
    variables, state, _ = env
    # Act
    result = _invoke(variables, "move", "--yes")
    # Assert
    assert "unique-secret-value" not in result.output


def test_cli_move_disabled_contacts_no_server(env):
    # Arrange
    variables, state, knob = env
    knob.write_text("notification:\n  notice_filing:\n    enabled: false\n")
    # Act
    _invoke(variables, "move", "--yes")
    # Assert
    assert state.commands == []


def test_cli_move_awaited_message_is_reported_as_arrived(env):
    # Arrange
    variables, state, _ = env
    # Act
    result = _invoke(
        variables, "move", "--yes", "--json", "--message-id", "<notice-1@example.org>"
    )
    # Assert
    assert json.loads(result.output)["arrived"] is True


def test_cli_move_absent_awaited_message_is_reported_and_exits_0(env):
    # Arrange
    variables, state, _ = env
    # Act
    result = _invoke(
        variables, "move", "--yes", "--json", "--message-id", "<absent@example.org>"
    )
    # Assert
    assert (result.exit_code, json.loads(result.output)["arrived"]) == (0, False)


def test_cli_move_without_a_parent_exits_2(env):
    # Arrange
    variables, state, _ = env
    del variables["SCITEX_NOTIFICATION_FILING_PARENT"]
    # Act
    result = _invoke(variables, "move", "--yes")
    # Assert
    assert result.exit_code == 2


def test_cli_move_without_a_parent_moves_nothing(env):
    # Arrange
    variables, state, _ = env
    del variables["SCITEX_NOTIFICATION_FILING_PARENT"]
    # Act
    _invoke(variables, "move", "--yes")
    # Assert
    assert state.uids("INBOX") == [1, 2, 3, 4, 5, 6]


def test_cli_move_has_no_option_to_name_a_destination(env):
    # Arrange
    variables, state, _ = env
    # Act
    result = _invoke(variables, "move", "--yes", "--folder", "Trash")
    # Assert
    assert (result.exit_code, state.commands) == (2, [])


def test_cli_move_invalid_knob_exits_2(env):
    # Arrange
    variables, state, knob = env
    knob.write_text(
        "notification:\n  notice_filing:\n    enabled: true\n"
        "    agents: {kkj: '../Trash'}\n"
    )
    # Act
    result = _invoke(variables, "move", "--yes")
    # Assert
    assert (result.exit_code, state.commands) == (2, [])


def test_cli_list_folders_names_the_subfolders(env):
    # Arrange
    variables, state, _ = env
    # Act
    result = _invoke(variables, "list-folders", "--json")
    # Assert
    assert json.loads(result.output)["folders"] == [
        "affairs",
        "kkj",
        "scitex ecosystem",
    ]


def test_cli_list_folders_names_no_folder_outside_the_parent(env):
    # Arrange
    variables, state, _ = env
    # Act
    result = _invoke(variables, "list-folders")
    # Assert
    assert ("Trash" in result.output, "Other" in result.output) == (False, False)


def test_cli_show_config_resolves_an_agents_folder(env):
    # Arrange
    variables, state, _ = env
    # Act
    result = _invoke(variables, "show-config", "--json", "--agent", "kkj")
    # Assert
    assert json.loads(result.output)["folder"] == "kkj"


def test_cli_show_config_contacts_no_server(env):
    # Arrange
    variables, state, _ = env
    # Act
    _invoke(variables, "show-config")
    # Assert
    assert state.commands == []


def test_cli_show_config_reports_new_mail_only(env):
    # Arrange
    variables, state, _ = env
    # Act
    result = _invoke(variables, "show-config", "--json")
    # Assert
    assert json.loads(result.output)["new_mail_only"] is True


# EOF
