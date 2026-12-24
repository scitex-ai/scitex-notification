"""End to end against the loopback IMAP server: named mails, one destination, checked."""

from __future__ import annotations

import json
import threading

import pytest

from scitex_notification._imap_archiver import GuardedIMAP4, check_imap_command
from scitex_notification._mail_moves import MoveRefused, describe_move, move_mails
from tests.scitex_notification._imap_archiver.conftest import (
    MailState,
    Message,
    _Handler,
    _Server,
    make_raw,
)

FROM, TO = "Trash", "Archive/Partners"


NEW = "Archive/&U9ZfFVFI-"


class _MoveHandler(_Handler):
    def do_CREATE(self, tag, args, state):
        state.folders[args.strip().strip('"')] = []
        self.send(f"{tag} OK created")

    def do_SUBSCRIBE(self, tag, args, state):
        state.subscribed.append(args.strip().strip('"'))
        self.send(f"{tag} OK subscribed")

    def do_UID(self, tag, args, state):
        if args.upper().startswith("MOVE") and state.deaf:
            return self.send(f"{tag} OK done")  # answers OK, moves nothing
        return super().do_UID(tag, args, state)


@pytest.fixture
def server():
    state = MailState()
    state.deaf, state.subscribed = False, []
    for uid in (1, 2, 3):
        state.add(FROM, Message(uid, {"\\Seen"}, make_raw(uid)))
    keeper = make_raw(4).replace(b"To: agent@example.org", b"To: keeper@scitex.ai")
    state.add(FROM, Message(4, set(), keeper))
    state.add(TO, Message(1, set(), make_raw(50)))
    tcp = _Server(("127.0.0.1", 0), _MoveHandler)
    tcp.state = state
    threading.Thread(target=tcp.serve_forever, daemon=True).start()
    try:
        yield tcp.server_address, state
    finally:
        tcp.shutdown()
        tcp.server_close()


def validity(address, folder=FROM):
    client = GuardedIMAP4(*address)
    client.login("me", "pw")
    client.select(folder, readonly=True)
    value = client.response("UIDVALIDITY")[1][-1].decode()
    client.logout()
    return value


def run(server, tmp_path, **options):
    client = GuardedIMAP4(*server[0])
    client.login("me", "pw")
    options = {
        "folder": FROM,
        "destination": TO,
        "uids": [1, 3],
        "uidvalidity": validity(server[0]),
        "log_path": tmp_path / "logs" / "moves.jsonl",
        **options,
    }
    try:
        return move_mails(client, **options)
    finally:
        client.logout()


def counts(state):
    return len(state.folders[FROM]), len(state.folders[TO])


def test_a_dry_run_moves_nothing(server, tmp_path):
    # Arrange
    before = counts(server[1])
    # Act
    plan = run(server, tmp_path)
    # Assert
    assert (plan.to_move, counts(server[1]), plan.error) == ([1, 3], before, "")


def test_only_the_named_mails_move(server, tmp_path):
    # Arrange
    # Act
    plan = run(server, tmp_path, apply=True)
    # Assert
    left = [m.uid for m in server[1].folders[FROM]]
    assert (plan.moved, left, plan.error) == ([1, 3], [2, 4], "")


def test_the_read_flag_stays(server, tmp_path):
    # Arrange
    # Act
    run(server, tmp_path, apply=True, uids=[1])
    # Assert
    assert "\\Seen" in server[1].folders[TO][-1].flags


def test_mail_that_names_the_keeper_stays(server, tmp_path):
    # Arrange
    # Act
    plan = run(server, tmp_path, apply=True, uids=[4])
    # Assert
    assert (plan.protected, counts(server[1])) == ([4], (4, 1))


def test_a_renumbered_folder_is_refused(server, tmp_path):
    # Arrange
    # Act
    plan = run(server, tmp_path, apply=True, uidvalidity="999")
    # Assert
    assert ("renumbered" in plan.error, counts(server[1])) == (True, (4, 1))


def test_a_destination_that_does_not_exist_is_refused(server, tmp_path):
    # Arrange
    # Act
    plan = run(server, tmp_path, apply=True, destination="Archive/None")
    # Assert
    assert ("does not exist" in plan.error, len(server[1].folders[FROM])) == (True, 4)


def test_a_new_destination_is_made_and_subscribed(server, tmp_path):
    # Arrange
    # Act
    plan = run(server, tmp_path, apply=True, destination=NEW, create=True)
    # Assert
    state = server[1]
    assert (plan.moved, len(state.folders[NEW]), state.subscribed, plan.error) == (
        [1, 3],
        2,
        [NEW],
        "",
    )


@pytest.mark.parametrize("options", [{"uidvalidity": "999"}, {"uids": [4, 77]}])
def test_no_folder_is_made_when_nothing_can_move(server, tmp_path, options):
    # Arrange
    # Act
    run(server, tmp_path, apply=True, destination=NEW, create=True, **options)
    # Assert
    assert (NEW in server[1].folders, server[1].subscribed) == (False, [])


def test_a_folder_left_unsubscribed_is_subscribed_by_the_next_run(server, tmp_path):
    # Arrange
    server[1].folders[NEW] = []
    # Act
    plan = run(server, tmp_path, apply=True, destination=NEW, create=True)
    # Assert
    assert (plan.moved, plan.creates, server[1].subscribed) == ([1, 3], False, [NEW])


def test_a_dry_run_makes_no_folder(server, tmp_path):
    # Arrange
    # Act
    plan = run(server, tmp_path, destination=NEW, create=True)
    # Assert
    assert (plan.creates, plan.to_move, NEW in server[1].folders) == (
        True,
        [1, 3],
        False,
    )


@pytest.mark.parametrize(
    "command",
    [
        ("CREATE", '"Other"'),
        ("SUBSCRIBE", '"Archive"'),
        ("DELETE", f'"{NEW}"'),
        ("RENAME", f'"{NEW}"', '"x"'),
        ("UNSUBSCRIBE", f'"{NEW}"'),
    ],
)
def test_the_folder_permission_covers_one_name_only(command):
    # Arrange
    # Act
    # Assert
    with pytest.raises(PermissionError):
        check_imap_command(*command, create=NEW)


def test_without_permission_no_folder_can_be_made():
    # Arrange
    # Act
    # Assert
    with pytest.raises(PermissionError):
        check_imap_command("CREATE", f'"{NEW}"')


def test_an_ok_without_effect_is_an_error(server, tmp_path):
    # Arrange
    server[1].deaf = True
    # Act
    plan = run(server, tmp_path, apply=True)
    # Assert
    assert (plan.moved, "not confirmed" in plan.error) == ([], True)


def test_limit_moves_only_the_first(server, tmp_path):
    # Arrange
    # Act
    plan = run(server, tmp_path, apply=True, limit=1)
    # Assert
    assert (plan.moved, counts(server[1])) == ([1], (3, 2))


def test_the_log_names_each_mail_by_its_hash_only(server, tmp_path):
    # Arrange
    # Act
    run(server, tmp_path, apply=True)
    # Assert
    text = (tmp_path / "logs" / "moves.jsonl").read_text()
    rows = [json.loads(line) for line in text.splitlines()]
    moved = [r for r in rows if r["status"] == "moved"]
    assert (len(moved), all(r["message_id_sha256"] for r in moved), "@" in text) == (
        2,
        True,
        False,
    )


def test_the_same_folder_twice_is_refused(server, tmp_path):
    # Arrange
    # Act
    # Assert
    with pytest.raises(MoveRefused):
        run(server, tmp_path, destination=FROM)


def test_the_line_for_people_has_no_subject(server, tmp_path):
    # Arrange
    plan = run(server, tmp_path)
    # Act
    line = describe_move(plan)
    # Assert
    assert line == "Trash -> Archive/Partners: 2 asked, would move (dry run): 2"


# EOF
