"""`scitex-notification drafts put|list` against the loopback server."""

from __future__ import annotations

import email
import email.policy
import json
from email.utils import getaddresses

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


def _schedule(state, at="Mon, 7 Dec 2026 08:30:00 +0900", recur="", folder="Drafts"):
    raw = "From: o@example.org\r\nTo: bob@example.org\r\nSubject: queued\r\n"
    raw += f"X-Send-Later-At: {at}\r\n"
    raw += f"X-Send-Later-Recur: {recur}\r\n" if recur else ""
    state.folders.setdefault(folder, [])
    state.add(folder, (raw + "\r\nx\r\n").encode(), {"\\Draft"})


def _list(variables, *extra):
    return CliRunner().invoke(cli, ["drafts", "list", *extra], env=variables)


def test_cli_list_marks_a_scheduled_draft_in_tokyo_time(env):
    # Arrange
    variables, body, state = env
    _schedule(state, at="Sun, 6 Dec 2026 15:30:00 -0800")
    # Act
    result = _list(variables)
    # Assert
    assert "⏰ send-later 2026-12-07 08:30 JST  " in result.output


def test_cli_list_shows_the_recurrence(env):
    # Arrange
    variables, body, state = env
    _schedule(state, recur="daily / 3")
    # Act
    result = _list(variables)
    # Assert
    assert "⏰ send-later 2026-12-07 08:30 JST (recur: daily / 3)  " in result.output


def test_cli_list_shows_an_unparseable_send_time_as_written(env):
    # Arrange
    variables, body, state = env
    _schedule(state, at="next tuesday")
    # Act
    result = _list(variables)
    # Assert
    assert "⏰ send-later UNPARSED 'next tuesday'  " in result.output


def test_cli_list_does_not_mark_an_unscheduled_draft(env):
    # Arrange
    variables, body, state = env
    _put(variables, body, "--draft-id", "one")
    # Act
    result = _list(variables)
    # Assert
    assert "send-later" not in result.output.splitlines()[3]


def test_cli_list_scheduled_keeps_only_scheduled_drafts(env):
    # Arrange
    variables, body, state = env
    _put(variables, body, "--draft-id", "one")
    _schedule(state)
    # Act
    result = _list(variables, "--scheduled", "--json")
    # Assert
    assert [d["subject"] for d in json.loads(result.output)["drafts"]] == ["queued"]


def test_cli_list_unscheduled_keeps_only_unscheduled_drafts(env):
    # Arrange
    variables, body, state = env
    _put(variables, body, "--draft-id", "one")
    _schedule(state)
    # Act
    result = _list(variables, "--unscheduled", "--json")
    # Assert
    assert [d["draft_id"] for d in json.loads(result.output)["drafts"]] == ["one"]


def test_cli_list_counts_the_scheduled_drafts(env):
    # Arrange
    variables, body, state = env
    _put(variables, body, "--draft-id", "one")
    _schedule(state)
    # Act
    result = _list(variables, "--json")
    # Assert
    assert json.loads(result.output)["scheduled"] == 1


def test_cli_list_refuses_an_unknown_time_zone(env):
    # Arrange
    variables, body, state = env
    # Act
    result = _list(variables, "--tz", "Mars/Olympus")
    # Assert
    assert result.exit_code == 2


def test_cli_list_names_the_mailbox_of_a_draft_in_the_subfolder(env):
    # Arrange
    variables, body, state = env
    _schedule(state, folder="Drafts/Send Later")
    # Act
    result = _list(variables)
    # Assert
    assert (
        "  [Drafts/Send Later] uid 1  ⏰ send-later 2026-12-07 08:30 JST"
        in result.output
    )


def test_cli_list_names_the_folders_it_examined(env):
    # Arrange
    variables, body, state = env
    _schedule(state, folder="Drafts/Send Later")
    # Act
    result = _list(variables)
    # Assert
    assert result.output.splitlines()[1:3] == [
        "  examined: Drafts, Drafts/Send Later",
        "  Drafts/Send Later: subscribed, 1 message(s)",
    ]


def test_cli_list_says_when_there_is_no_subfolder(env):
    # Arrange
    variables, body, state = env
    # Act
    result = _list(variables)
    # Assert
    assert "  no 'Send Later' subfolder of Drafts on the server\n" in result.output


def test_cli_list_json_names_the_send_later_mailbox(env):
    # Arrange
    variables, body, state = env
    _schedule(state, folder="Drafts/Send Later")
    # Act
    result = _list(variables, "--json")
    # Assert
    assert json.loads(result.output)["send_later_mailbox"] == "Drafts/Send Later"


def test_cli_list_reads_a_subfolder_named_by_option(env):
    # Arrange
    variables, body, state = env
    _schedule(state, folder="Drafts/Queue")
    # Act
    result = _list(variables, "--send-later-folder", "Queue", "--json")
    # Assert
    assert json.loads(result.output)["scheduled"] == 1


def test_cli_list_reads_a_subfolder_named_by_environment(env):
    # Arrange
    variables, body, state = env
    variables["SCITEX_NOTIFICATION_DRAFTS_SEND_LATER_FOLDER"] = "Queue"
    _schedule(state, folder="Drafts/Queue")
    # Act
    result = _list(variables, "--json")
    # Assert
    assert json.loads(result.output)["scheduled"] == 1


def test_cli_list_fails_when_the_subfolder_cannot_be_opened(env):
    # Arrange
    variables, body, state = env
    _schedule(state, folder="Drafts/Send Later")
    state.refuse_examine.add("Drafts/Send Later")
    # Act
    result = _list(variables)
    # Assert
    assert (result.exit_code, "Drafts/Send Later" in result.output) == (2, True)


def test_cli_list_says_when_the_subfolder_is_not_subscribed(env):
    # Arrange
    variables, body, state = env
    _schedule(state, folder="Drafts/Send Later")
    state.unsubscribed.add("Drafts/Send Later")
    # Act
    result = _list(variables)
    # Assert
    assert "Drafts/Send Later: NOT subscribed (a mail client hides it)" in result.output


def test_cli_list_names_a_folder_of_that_name_elsewhere(env):
    # Arrange
    variables, body, state = env
    state.folders["Archive/Send Later"] = []
    # Act
    result = _list(variables)
    # Assert
    assert "a folder of that name elsewhere: Archive/Send Later" in result.output


def _show(variables, *extra):
    return CliRunner().invoke(cli, ["drafts", "show", *extra], env=variables)


def test_cli_show_prints_the_body(env):
    # Arrange
    variables, body, state = env
    _schedule(state, folder="Drafts/Send Later")
    # Act
    result = _show(variables, "--mailbox", "Drafts/Send Later", "--uid", "1")
    # Assert
    assert result.output.endswith("\nx\n\n")


def test_cli_show_prints_the_schedule(env):
    # Arrange
    variables, body, state = env
    _schedule(state, folder="Drafts/Send Later")
    # Act
    result = _show(variables, "--mailbox", "Drafts/Send Later", "--uid", "1")
    # Assert
    assert "⏰ send-later 2026-12-07 08:30 JST\n" in result.output


def test_cli_show_json_carries_the_text(env):
    # Arrange
    variables, body, state = env
    _put(variables, body, "--draft-id", "one")
    # Act
    result = _show(variables, "--mailbox", "Drafts", "--uid", "1", "--json")
    # Assert
    assert json.loads(result.output)["text"] == "Thanks, I will reply soon.\n"


def test_cli_show_refuses_the_inbox(env):
    # Arrange
    variables, body, state = env
    # Act
    result = _show(variables, "--mailbox", "INBOX", "--uid", "1")
    # Assert
    assert (result.exit_code, "not readable here" in result.output) == (2, True)


def test_cli_show_never_prints_the_password(env):
    # Arrange
    variables, body, state = env
    _put(variables, body, "--draft-id", "one")
    # Act
    result = _show(variables, "--mailbox", "Drafts", "--uid", "1")
    # Assert
    assert "pw" not in result.output.replace("reply", "")


def _put_to(variables, body, *args):
    base = ["drafts", "put", "--subject", "Re: hi", "--body-file", str(body)]
    return CliRunner().invoke(cli, [*base, *args], env=variables)


def _stored_addresses(state, header):
    stored = email.message_from_bytes(
        state.folders["Drafts"][0].raw, policy=email.policy.default
    )
    values = [str(v) for v in stored.get_all(header, [])]
    return [address for _name, address in getaddresses(values)]


def test_cli_put_japanese_display_name_stores_a_real_address(env):
    # Arrange
    variables, body, state = env
    # Act
    _put_to(variables, body, "--to", "山口 和美 様 <k-yamaguchi@example.org>")
    # Assert
    assert _stored_addresses(state, "To") == ["k-yamaguchi@example.org"]


def test_cli_put_repeated_and_comma_separated_to(env):
    # Arrange
    variables, body, state = env
    args = ["--to", "a@example.org, b@example.org", "--to", "c@example.org"]
    # Act
    _put_to(variables, body, *args)
    # Assert
    assert _stored_addresses(state, "To") == [
        "a@example.org",
        "b@example.org",
        "c@example.org",
    ]


def test_cli_put_cc_stores_a_cc_header(env):
    # Arrange
    variables, body, state = env
    # Act
    _put_to(variables, body, "--to", "a@example.org", "--cc", "b@example.org")
    # Assert
    assert _stored_addresses(state, "Cc") == ["b@example.org"]


def test_cli_put_repeated_and_comma_separated_cc(env):
    # Arrange
    variables, body, state = env
    args = [
        "--cc",
        "叶賀先生 <kano@example.org>, b@example.org",
        "--cc",
        "c@example.org",
    ]
    # Act
    _put_to(variables, body, "--to", "a@example.org", *args)
    # Assert
    assert _stored_addresses(state, "Cc") == [
        "kano@example.org",
        "b@example.org",
        "c@example.org",
    ]


def test_cli_put_reports_cc_in_the_summary(env):
    # Arrange
    variables, body, _state = env
    args = ["--to", "a@example.org", "--cc", "b@example.org", "--dry-run"]
    # Act
    result = _put_to(variables, body, *args)
    # Assert
    assert json.loads(result.output)["cc"] == "b@example.org"


def test_cli_put_invalid_to_exits_2(env):
    # Arrange
    variables, body, _state = env
    # Act
    result = _put_to(variables, body, "--to", "山口 和美 様")
    # Assert
    assert result.exit_code == 2


def test_cli_put_invalid_cc_exits_2(env):
    # Arrange
    variables, body, _state = env
    # Act
    result = _put_to(variables, body, "--to", "a@example.org", "--cc", "nobody")
    # Assert
    assert result.exit_code == 2


def test_cli_put_invalid_cc_places_nothing(env):
    # Arrange
    variables, body, state = env
    # Act
    _put_to(variables, body, "--to", "a@example.org", "--cc", "nobody")
    # Assert
    assert len(state.folders["Drafts"]) == 0


def test_cli_put_invalid_recipient_says_why(env):
    # Arrange
    variables, body, _state = env
    # Act
    result = _put_to(variables, body, "--to", "山口 和美 様 <>")
    # Assert
    assert "without a valid address" in json.loads(result.output)["error"]


def test_cli_show_prints_the_cc_of_a_placed_draft(env):
    # Arrange
    variables, body, state = env
    _put_to(variables, body, "--to", "a@example.org", "--cc", "b@example.org")
    uid = str(state.folders["Drafts"][0].uid)
    # Act
    result = _show(variables, "--mailbox", "Drafts", "--uid", uid, "--json")
    # Assert
    assert json.loads(result.output)["cc"] == "b@example.org"


def test_cli_show_refuses_a_draft_copied_to_a_protected_recipient(env):
    # Arrange
    variables, body, state = env
    _put_to(variables, body, "--to", "a@example.org", "--cc", "keeper@scitex.ai")
    uid = str(state.folders["Drafts"][0].uid)
    # Act
    result = _show(variables, "--mailbox", "Drafts", "--uid", uid)
    # Assert
    assert result.exit_code == 2


# EOF
