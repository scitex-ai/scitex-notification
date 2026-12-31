"""`scitex-notification notices show-config|list-folders|move` on the loopback server."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from scitex_notification._cli._main import cli
from tests.scitex_notification._notice_filing.conftest import (  # noqa: F401
    ARRIVED,
    OWNER,
    PARENT,
    SENDER,
    Message,
    imap_server,
    notice,
    seed,
)

KNOB = """
notification:
  notice_filing:
    enabled: true
    default_folder: scitex ecosystem
    agents: {office: office, affairs: affairs}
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
        "office",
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
        "    agents: {office: '../Trash'}\n"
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
        "office",
        "scitex ecosystem",
    ]


def test_cli_list_folders_names_no_folder_outside_the_parent(env):
    # Arrange
    variables, state, _ = env
    # Act
    result = _invoke(variables, "list-folders")
    # Assert
    assert ("Trash" in result.output, "Other" in result.output) == (False, False)


def _verbs(state):
    """The IMAP command words the server received, in order."""
    return [line.split(" ", 2)[1].upper() for line in state.commands]


def test_cli_list_folders_all_names_lists_every_folder(env):
    # Arrange
    variables, state, _ = env
    # Act
    result = _invoke(variables, "list-folders", "--all-names", "--json")
    # Assert
    assert [entry["raw"] for entry in json.loads(result.output)["names"]] == list(
        state.folders
    )


def test_cli_list_folders_all_names_issues_one_list_and_no_other_mailbox_command(env):
    # Arrange
    variables, state, _ = env
    # Act
    _invoke(variables, "list-folders", "--all-names", "--json")
    # Assert
    assert [v for v in _verbs(state) if v not in ("CAPABILITY", "LOGIN", "LOGOUT")] == [
        "LIST"
    ]


@pytest.mark.parametrize("verb", ["SELECT", "EXAMINE", "STATUS", "FETCH", "UID"])
def test_cli_list_folders_all_names_never_opens_or_reads_a_folder(env, verb):
    # Arrange
    variables, state, _ = env
    # Act
    _invoke(variables, "list-folders", "--all-names")
    # Assert
    assert verb not in _verbs(state)


def test_cli_list_folders_all_names_prints_names_only(env):
    # Arrange
    variables, state, _ = env
    # Act
    result = _invoke(variables, "list-folders", "--all-names", "--json")
    # Assert
    assert {key for entry in json.loads(result.output)["names"] for key in entry} == {
        "name",
        "raw",
    }


def test_cli_list_folders_all_names_keeps_the_server_spelling(env):
    # Arrange: a non-ASCII name (modified UTF-7 on the wire) with a trailing space
    variables, state, _ = env
    state.folders["&MKgw,DC4MKcw8zDI- "] = []
    # Act
    result = _invoke(variables, "list-folders", "--all-names", "--json")
    # Assert
    assert json.loads(result.output)["names"][-1] == {
        "name": "エージェント ",
        "raw": "&MKgw,DC4MKcw8zDI- ",
    }


def test_cli_list_folders_all_names_works_without_the_pinned_parent(env):
    # Arrange
    variables, state, _ = env
    variables["SCITEX_NOTIFICATION_FILING_PARENT"] = "Not on the server"
    # Act
    result = _invoke(variables, "list-folders", "--all-names", "--json")
    # Assert
    assert json.loads(result.output)["success"] is True


def test_cli_list_folders_without_all_names_still_refuses_a_missing_parent(env):
    # Arrange
    variables, state, _ = env
    variables["SCITEX_NOTIFICATION_FILING_PARENT"] = "Not on the server"
    # Act
    result = _invoke(variables, "list-folders", "--json")
    # Assert
    assert json.loads(result.output)["success"] is False


def test_cli_list_folders_all_names_never_prints_the_password(env):
    # Arrange
    variables, state, _ = env
    # Act
    result = _invoke(variables, "list-folders", "--all-names")
    # Assert
    assert "unique-secret-value" not in result.output


def test_cli_show_config_resolves_an_agents_folder(env):
    # Arrange
    variables, state, _ = env
    # Act
    result = _invoke(variables, "show-config", "--json", "--agent", "office")
    # Assert
    assert json.loads(result.output)["folder"] == "office"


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


def _file_two(state):
    """Two notices already filed under the parent: office unread, affairs read."""
    for folder, number, agent, flags in (
        (f"{PARENT}/office", 11, "office", set()),
        (f"{PARENT}/affairs", 12, "affairs", {"\\Seen"}),
    ):
        state.add(folder, Message(1, flags, notice(number, agent), ARRIVED))


def test_cli_restore_without_yes_moves_nothing(env):
    # Arrange
    variables, state, _ = env
    _file_two(state)
    # Act
    _invoke(variables, "restore")
    # Assert
    assert len(state.folders["INBOX"]) == 6


def test_cli_restore_dry_run_reports_the_counts(env):
    # Arrange
    variables, state, _ = env
    _file_two(state)
    # Act
    result = _invoke(variables, "restore", "--json")
    # Assert
    assert [
        (f["folder"], f["found"], f["unread"])
        for f in json.loads(result.output)["folders"]
    ] == [("affairs", 1, 0), ("office", 1, 1), ("scitex ecosystem", 0, 0)]


def test_cli_restore_yes_moves_the_filed_mail_to_inbox(env):
    # Arrange
    variables, state, _ = env
    _file_two(state)
    # Act
    _invoke(variables, "restore", "--yes")
    # Assert
    assert len(state.folders["INBOX"]) == 8


def test_cli_restore_dry_run_wins_over_yes(env):
    # Arrange
    variables, state, _ = env
    _file_two(state)
    # Act
    _invoke(variables, "restore", "--yes", "--dry-run")
    # Assert
    assert len(state.folders["INBOX"]) == 6


def test_cli_restore_works_with_filing_disabled(env):
    # Arrange
    variables, state, knob = env
    knob.write_text(KNOB.replace("enabled: true", "enabled: false"), encoding="utf-8")
    _file_two(state)
    # Act
    result = _invoke(variables, "restore", "--yes", "--json")
    # Assert
    assert json.loads(result.output)["moved"] == 2


def test_cli_restore_takes_no_folder_argument(env):
    # Arrange
    variables, state, _ = env
    _file_two(state)
    # Act
    result = _invoke(variables, "restore", "--yes", "--folder", "Trash")
    # Assert
    assert result.exit_code == 2


def test_cli_restore_output_never_holds_the_password(env):
    # Arrange
    variables, state, _ = env
    _file_two(state)
    # Act
    result = _invoke(variables, "restore", "--yes", "--json")
    # Assert
    assert "unique-secret-value" not in result.output


def _junk(env):
    """Add a junk folder holding one of our notices and one stranger's mail."""
    variables, state, knob = env
    state.folders["junk"] = []
    verdict = (
        "Authentication-Results: mx.example.org; dkim=pass header.d=example.org\r\n"
    )
    state.add("junk", Message(1, set(), notice(31, "office", extra=verdict), ARRIVED))
    state.add(
        "junk",
        Message(2, set(), notice(32, "office", sender="stranger@example.org"), ARRIVED),
    )
    state.add("junk", Message(3, set(), notice(33, "office"), ARRIVED))
    return (
        {
            **variables,
            "SCITEX_NOTIFICATION_FILING_AUTHSERV": "mx.example.org",
            "SCITEX_NOTIFICATION_FILING_JUNK": "junk",
        },
        state,
        knob,
    )


def test_cli_rescue_without_yes_moves_nothing(env):
    # Arrange
    variables, state, _ = _junk(env)
    # Act
    _invoke(variables, "rescue")
    # Assert
    assert state.uids("junk") == [1, 2, 3]


def test_cli_rescue_yes_moves_only_our_notice(env):
    # Arrange
    variables, state, _ = _junk(env)
    # Act
    _invoke(variables, "rescue", "--yes")
    # Assert
    assert state.uids("junk") == [2, 3]


def test_cli_rescue_dry_run_wins_over_yes(env):
    # Arrange
    variables, state, _ = _junk(env)
    # Act
    _invoke(variables, "rescue", "--yes", "--dry-run")
    # Assert
    assert state.uids("junk") == [1, 2, 3]


def test_cli_rescue_json_lists_our_notice(env):
    # Arrange
    variables, _, _ = _junk(env)
    # Act
    result = _invoke(variables, "rescue", "--json")
    # Assert
    assert [m["subject"] for m in json.loads(result.output)["folders"][0]["ours"]] == [
        "[SciTeX-office] DONE: item 31"
    ]


def test_cli_rescue_all_lists_the_other_mail(env):
    # Arrange
    variables, _, _ = _junk(env)
    # Act
    result = _invoke(variables, "rescue", "--all", "--json")
    # Assert
    assert [m["uid"] for m in json.loads(result.output)["folders"][0]["others"]] == [2]


def test_cli_rescue_auto_is_off_by_default(env):
    # Arrange
    variables, state, _ = _junk(env)
    # Act
    _invoke(variables, "rescue", "--yes", "--auto")
    # Assert
    assert state.uids("junk") == [1, 2, 3]


def test_cli_rescue_auto_off_contacts_no_server(env):
    # Arrange
    variables, state, _ = _junk(env)
    # Act
    _invoke(variables, "rescue", "--yes", "--auto")
    # Assert
    assert state.commands == []


def test_cli_rescue_auto_moves_when_the_knob_is_on(env):
    # Arrange
    variables, state, knob = _junk(env)
    knob.write_text(KNOB + "  junk_rescue:\n    enabled: true\n", encoding="utf-8")
    # Act
    _invoke(variables, "rescue", "--yes", "--auto")
    # Assert
    assert state.uids("junk") == [2, 3]


def test_cli_rescue_waits_for_the_awaited_notice_only_briefly(env):
    # Arrange
    variables, state, _ = _junk(env)
    # Act
    result = _invoke(
        variables, "rescue", "--yes", "--json", "--message-id", "<absent@example.org>"
    )
    # Assert
    assert json.loads(result.output)["moved"] == 1


def test_cli_rescue_without_a_pinned_junk_folder_is_refused(env):
    # Arrange
    variables, _, _ = env
    # Act
    result = _invoke(variables, "rescue", "--yes")
    # Assert
    assert result.exit_code == 2


def test_cli_rescue_takes_no_folder_argument(env):
    # Arrange
    variables, _, _ = _junk(env)
    # Act
    result = _invoke(variables, "rescue", "--yes", "--junk", "INBOX")
    # Assert
    assert result.exit_code == 2


def test_cli_rescue_output_never_holds_the_password(env):
    # Arrange
    variables, _, _ = _junk(env)
    # Act
    result = _invoke(variables, "rescue", "--yes", "--all", "--why", "--json")
    # Assert
    assert "unique-secret-value" not in result.output


def test_cli_rescue_json_marks_the_unauthenticated_notice(env):
    # Arrange
    variables, _, _ = _junk(env)
    # Act
    result = _invoke(variables, "rescue", "--json")
    # Assert
    assert [
        (m["uid"], m["verified"])
        for m in json.loads(result.output)["folders"][0]["unverified"]
    ] == [(3, False)]


def _two_junk_folders(env):
    """junk (as _junk) plus a second folder "Junk" holding one verified notice."""
    variables, state, knob = _junk(env)
    verdict = (
        "Authentication-Results: mx.example.org; dkim=pass header.d=example.org\r\n"
    )
    state.folders["Junk"] = []
    state.add("Junk", Message(1, set(), notice(34, "office", extra=verdict), ARRIVED))
    return (
        {
            **variables,
            "SCITEX_NOTIFICATION_FILING_AUTHSERV": "mx.example.org",
            "SCITEX_NOTIFICATION_FILING_JUNK": "junk\nJunk",
        },
        state,
        knob,
    )


def test_cli_rescue_reads_each_pinned_junk_folder(env):
    # Arrange
    variables, _, _ = _two_junk_folders(env)
    # Act
    result = _invoke(variables, "rescue", "--json")
    # Assert
    assert [
        (f["folder"], f["to_move"]) for f in json.loads(result.output)["folders"]
    ] == [("junk", 1), ("Junk", 1)]


def test_cli_rescue_yes_moves_from_each_pinned_junk_folder(env):
    # Arrange
    variables, state, _ = _two_junk_folders(env)
    # Act
    _invoke(variables, "rescue", "--yes")
    # Assert
    assert (state.uids("junk"), state.uids("Junk")) == ([2, 3], [])


def test_cli_rescue_refuses_a_name_in_the_wrong_case(env):
    # Arrange
    variables, state, _ = _two_junk_folders(env)
    variables = {**variables, "SCITEX_NOTIFICATION_FILING_JUNK": "JUNK"}
    # Act
    result = _invoke(variables, "rescue", "--yes")
    # Assert
    assert result.exit_code == 2


@pytest.mark.parametrize("pin", ["INBOX", "Inbox", "Sent ", "junk\nInbox", PARENT])
def test_cli_rescue_refuses_a_reserved_pin(env, pin):
    # Arrange
    variables, state, _ = _junk(env)
    variables = {**variables, "SCITEX_NOTIFICATION_FILING_JUNK": pin}
    # Act
    _invoke(variables, "rescue", "--yes")
    # Assert
    assert len(state.folders["INBOX"]) == 6


@pytest.mark.parametrize("authserv", [None, "", "mx example.org", "mx.example.org; x"])
def test_cli_rescue_without_a_pinned_authserv_is_refused(env, authserv):
    # Arrange
    variables, _, _ = _junk(env)
    variables = dict(variables, SCITEX_NOTIFICATION_FILING_AUTHSERV=authserv)
    # Act
    result = _invoke(variables, "rescue", "--yes")
    # Assert
    assert result.exit_code == 2


def test_cli_rescue_without_a_pinned_authserv_moves_nothing(env):
    # Arrange
    variables, state, _ = _junk(env)
    del variables["SCITEX_NOTIFICATION_FILING_AUTHSERV"]
    # Act
    _invoke(variables, "rescue", "--yes")
    # Assert
    assert len(state.folders["junk"]) == 3


def test_cli_rescue_under_another_pin_moves_nothing(env):
    # Arrange
    variables, state, _ = _junk(env)
    variables["SCITEX_NOTIFICATION_FILING_AUTHSERV"] = "mx.example.com"
    # Act
    _invoke(variables, "rescue", "--yes")
    # Assert
    assert len(state.folders["junk"]) == 3


def test_cli_rescue_why_shows_the_received_trace(env):
    # Arrange
    variables, _, _ = _junk(env)
    # Act
    result = _invoke(variables, "rescue", "--why")
    # Assert
    assert "received: {'by': " in result.output


# EOF
