"""`scitex-notification drafts trash|set-cc` against the loopback server."""

from __future__ import annotations

import email
import json
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from scitex_notification._cli._main import cli
from tests.scitex_notification._imap_drafts.conftest import (  # noqa: F401
    PLAIN,
    QUEUED,
    drafts_box,
)

SEND_LATER = "Drafts/Send Later"
WRITES = {"UID MOVE", "UID COPY", "UID STORE", "UID EXPUNGE", "EXPUNGE", "APPEND"}


@pytest.fixture
def env(drafts_box, tmp_path):  # noqa: F811
    host, port, state = drafts_box
    # Far from 08:30 JST on 7 Dec 2026 whenever the tests run.
    state.folders[SEND_LATER][0].raw = QUEUED.replace(b"7 Dec 2026", b"7 Dec 2096")
    variables = {
        "SCITEX_NOTIFICATION_DRAFTS_USER": "owner@example.org",
        "SCITEX_NOTIFICATION_DRAFTS_PASSWORD": "unique-secret-value",
        "SCITEX_NOTIFICATION_DRAFTS_IMAP_HOST": host,
        "SCITEX_NOTIFICATION_DRAFTS_IMAP_PORT": str(port),
        "SCITEX_NOTIFICATION_DRAFTS_IMAP_TLS": "0",
        "SCITEX_NOTIFICATION_DRAFTS_LOG": str(tmp_path / "log" / "drafts.jsonl"),
    }
    return variables, state


def _invoke(env, *args):
    variables, state = env
    result = CliRunner().invoke(cli, ["drafts", *args], env=variables)
    try:
        payload = json.loads(result.output)
    except ValueError:
        payload = None
    return SimpleNamespace(
        code=result.exit_code,
        output=result.output,
        json=payload,
        state=state,
        verbs=set(state.verbs()),
    )


def _trash(env, *args):
    return _invoke(env, "trash", "--mailbox", SEND_LATER, "--uid", "1", *args)


def _set_cc(env, *args):
    return _invoke(
        env, "set-cc", "--mailbox", SEND_LATER, "--uid", "1", "--cc", "office@x.org", *args
    )


def test_cli_trash_is_a_dry_run_by_default(env):
    # Arrange
    variables = env
    # Act
    run = _trash(variables)
    # Assert
    assert (run.code, run.json["dry_run"], run.verbs & WRITES) == (0, True, set())


def test_cli_trash_dry_run_prints_the_message(env):
    # Arrange
    variables = env
    # Act
    (message,) = _trash(variables).json["messages"]
    # Assert
    assert (message["uid"], message["subject"], message["cc"]) == (1, "見積", "")


def test_cli_trash_dry_run_prints_the_send_time_in_japan_time(env):
    # Arrange
    variables = env
    # Act
    (message,) = _trash(variables).json["messages"]
    # Assert
    assert message["send_later_local"] == "⏰ send-later 2096-12-07 08:30 JST"


def test_cli_trash_yes_moves_the_message_to_trash(env):
    # Arrange
    variables = env
    # Act
    run = _trash(variables, "--yes")
    # Assert
    assert (run.state.uids(SEND_LATER), run.state.uids("Trash")) == ([], [1])


def test_cli_trash_yes_reports_success(env):
    # Arrange
    variables = env
    # Act
    run = _trash(variables, "--yes")
    # Assert
    assert (run.code, run.json["success"], run.json["verified"]) == (0, True, True)


def test_cli_trash_dry_run_flag_wins_over_yes(env):
    # Arrange
    variables = env
    # Act
    run = _trash(variables, "--yes", "--dry-run")
    # Assert
    assert (run.json["dry_run"], run.state.uids(SEND_LATER)) == (True, [1])


def test_cli_trash_takes_several_uids(env):
    # Arrange
    env[1].add("Drafts", PLAIN.replace(b"plain-1", b"plain-3"), {"\\Draft"})
    # Act
    run = _invoke(
        env, "trash", "--mailbox", "Drafts", "--uid", "1", "--uid", "3", "--yes"
    )
    # Assert
    assert (run.state.uids("Drafts"), run.state.uids("Trash")) == ([2], [1, 2])


def test_cli_trash_refuses_another_folder_with_exit_2(env):
    # Arrange
    variables = env
    # Act
    run = _invoke(variables, "trash", "--mailbox", "INBOX", "--uid", "1", "--yes")
    # Assert
    assert (run.code, run.json["success"], run.state.uids("INBOX")) == (2, False, [1])


def test_cli_trash_refuses_a_keeper_draft_with_exit_2(env):
    # Arrange
    variables = env
    # Act
    run = _invoke(variables, "trash", "--mailbox", "Drafts", "--uid", "2", "--yes")
    # Assert
    assert (run.code, run.state.uids("Drafts")) == (2, [1, 2])


def test_cli_trash_refuses_a_stale_uidvalidity(env):
    # Arrange
    variables = env
    # Act
    run = _trash(variables, "--yes", "--uidvalidity", "5")
    # Assert
    assert (run.code, run.state.uids(SEND_LATER)) == (2, [1])


def test_cli_trash_requires_a_uid(env):
    # Arrange
    variables = env
    # Act
    run = _invoke(variables, "trash", "--mailbox", "Drafts", "--yes")
    # Assert
    assert (run.code, run.state.commands) == (2, [])


def test_cli_trash_never_prints_the_password(env):
    # Arrange
    variables = env
    # Act
    run = _trash(variables, "--yes")
    # Assert
    assert "unique-secret-value" not in run.output


def test_cli_set_cc_is_a_dry_run_by_default(env):
    # Arrange
    variables = env
    # Act
    run = _set_cc(variables)
    # Assert
    assert (run.code, run.json["dry_run"], run.verbs & WRITES) == (0, True, set())


def test_cli_set_cc_dry_run_prints_cc_before_and_after(env):
    # Arrange
    variables = env
    # Act
    result = _set_cc(variables).json
    # Assert
    assert (result["before"]["cc"], result["after"]["cc"]) == ("", "office@x.org")


def test_cli_set_cc_dry_run_prints_the_same_send_time_twice(env):
    # Arrange
    variables = env
    # Act
    result = _set_cc(variables).json
    # Assert
    assert (
        result["before"]["send_later_local"],
        result["after"]["send_later_local"],
    ) == ("⏰ send-later 2096-12-07 08:30 JST",) * 2


def test_cli_set_cc_yes_replaces_the_draft(env):
    # Arrange
    variables = env
    # Act
    run = _set_cc(variables, "--yes")
    # Assert
    assert (run.code, run.json["replaced"], run.state.uids(SEND_LATER)) == (
        0,
        True,
        [2],
    )


def test_cli_set_cc_yes_writes_the_cc_header(env):
    # Arrange
    variables = env
    # Act
    run = _set_cc(variables, "--yes")
    # Assert
    assert (
        email.message_from_bytes(run.state.folders[SEND_LATER][0].raw)["Cc"]
        == "office@x.org"
    )


def test_cli_set_cc_yes_keeps_the_schedule_header(env):
    # Arrange
    variables = env
    # Act
    run = _set_cc(variables, "--yes")
    # Assert
    assert (
        email.message_from_bytes(run.state.folders[SEND_LATER][0].raw)[
            "X-Send-Later-At"
        ]
        == "Mon, 7 Dec 2096 08:30:00 +0900"
    )


def test_cli_set_cc_dry_run_flag_wins_over_yes(env):
    # Arrange
    variables = env
    # Act
    run = _set_cc(variables, "--yes", "--dry-run")
    # Assert
    assert (run.json["dry_run"], run.verbs & WRITES) == (True, set())


def test_cli_set_cc_refuses_an_invalid_address_with_exit_2(env):
    # Arrange
    variables = env
    # Act
    run = _invoke(
        variables, "set-cc", "--mailbox", SEND_LATER, "--uid", "1", "--cc", "nobody"
    )
    # Assert
    assert (run.code, run.json["success"]) == (2, False)


def test_cli_set_cc_refuses_another_folder_with_exit_2(env):
    # Arrange
    variables = env
    # Act
    run = _invoke(
        variables, "set-cc", "--mailbox", "INBOX", "--uid", "1", "--cc", "a@x.org"
    )
    # Assert
    assert (run.code, run.verbs & WRITES) == (2, set())


def test_cli_set_cc_exits_1_when_the_copy_fails_its_checks(env):
    # Arrange
    env[1].append_transform = lambda data: data.replace(b"--b1--", b"--b1-- ")
    # Act
    run = _set_cc(env, "--yes")
    # Assert
    assert (run.code, run.json["success"], run.state.uids(SEND_LATER)) == (
        1,
        False,
        [1, 2],
    )


def test_cli_set_cc_has_no_option_that_names_a_send_time(env):
    # Arrange
    variables = env
    # Act
    run = _invoke(variables, "set-cc", "--help")
    # Assert
    assert not any(
        word in run.output.lower() for word in ("--at", "--send-at", "--schedule")
    )


def test_cli_set_cc_never_prints_the_password(env):
    # Arrange
    variables = env
    # Act
    run = _set_cc(variables, "--yes")
    # Assert
    assert "unique-secret-value" not in run.output


def test_cli_drafts_help_lists_both_verbs(env):
    # Arrange
    variables = env
    # Act
    run = _invoke(variables, "--help")
    # Assert
    assert ("trash" in run.output, "set-cc" in run.output) == (True, True)


# EOF
