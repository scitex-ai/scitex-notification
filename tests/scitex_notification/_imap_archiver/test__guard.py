"""The IMAP guard: read-only by default, a narrow archive allowance on approval."""

from __future__ import annotations

import pytest

from scitex_notification._imap_archiver import GuardedIMAP4, check_imap_command

TRASH = "Trash"

READ_ONLY_REFUSED = [
    ("STORE", "1", "+FLAGS", "(\\Seen)"),
    ("COPY", "1", "Trash"),
    ("MOVE", "1", "Trash"),
    ("EXPUNGE",),
    ("CLOSE",),
    ("SELECT", "INBOX"),
    ("APPEND", "INBOX", "", "", "x"),
    ("DELETE", "Trash"),
    ("UID", "STORE", "1", "+FLAGS.SILENT", "(\\Deleted)"),
    ("UID", "MOVE", "1", "Trash"),
    ("UID", "COPY", "1", "Trash"),
    ("UID", "EXPUNGE", "1"),
    ("UID", "FETCH", "1", "(BODY[])"),
    ("UID", "FETCH", "1", "(RFC822)"),
    ("FETCH", "1", "(RFC822.TEXT)"),
]


@pytest.mark.parametrize("command", READ_ONLY_REFUSED)
def test_read_only_policy_refuses_mutations(command):
    # Arrange
    name, *args = command
    # Act
    call = lambda: check_imap_command(name, *args)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        call()


@pytest.mark.parametrize(
    "command",
    [
        ("EXAMINE", "INBOX"),
        ("LIST", '""', "*"),
        ("UID", "SEARCH", None, "UID", "1:5"),
        ("UID", "FETCH", "1", "(UID FLAGS BODY.PEEK[HEADER] RFC822.SIZE)"),
        ("LOGOUT",),
    ],
)
def test_read_only_policy_allows_reads(command):
    # Arrange
    name, *args = command
    # Act
    result = check_imap_command(name, *args)
    # Assert
    assert result is None


ARCHIVE_ALLOWED = [
    ("SELECT", "INBOX"),
    ("UID", "MOVE", "3,5", '"Trash"'),
    ("UID", "COPY", "3:5", '"Trash"'),
    ("UID", "STORE", "3", "+FLAGS.SILENT", "(\\Deleted)"),
    ("UID", "EXPUNGE", "3,4,5"),
]


@pytest.mark.parametrize("command", ARCHIVE_ALLOWED)
def test_archive_policy_allows_approved_commands(command):
    # Arrange
    name, *args = command
    # Act
    result = check_imap_command(name, *args, approved_uids={3, 4, 5}, destination=TRASH)
    # Assert
    assert result is None


ARCHIVE_REFUSED = [
    ("UID", "MOVE", "3,6", '"Trash"'),  # 6 is not approved
    ("UID", "MOVE", "1:*", '"Trash"'),  # open-ended set
    ("UID", "MOVE", "3", '"Archive"'),  # not the Trash
    ("UID", "STORE", "3", "-FLAGS", "(\\Seen)"),
    ("UID", "STORE", "3", "+FLAGS", "(\\Seen)"),
    ("UID", "EXPUNGE", "6"),
    ("EXPUNGE",),  # plain EXPUNGE removes every \Deleted message
    ("CLOSE",),  # CLOSE expunges implicitly
    ("STORE", "3", "+FLAGS.SILENT", "(\\Deleted)"),
    ("MOVE", "3", "Trash"),
]


@pytest.mark.parametrize("command", ARCHIVE_REFUSED)
def test_archive_policy_refuses_everything_else(command):
    # Arrange
    name, *args = command
    # Act
    call = lambda: check_imap_command(  # noqa: E731
        name, *args, approved_uids={3, 4, 5}, destination=TRASH
    )
    # Assert
    with pytest.raises(PermissionError):
        call()


def test_guarded_client_refuses_before_the_wire(imap_server):
    # Arrange
    host, port, state = imap_server
    state.folders["INBOX"] = []
    client = GuardedIMAP4(host, port)
    client.login("agent@example.org", "pw")
    client.select("INBOX", readonly=True)
    sent_before = list(state.commands)
    # Act
    try:
        client.uid("STORE", "1", "+FLAGS", "(\\Seen)")
    except PermissionError:
        pass
    client.logout()
    # Assert
    assert not any("STORE" in line for line in state.commands[len(sent_before) :])


def test_revoke_returns_the_client_to_read_only(imap_server):
    # Arrange
    host, port, state = imap_server
    state.folders["INBOX"] = []
    client = GuardedIMAP4(host, port)
    client.login("agent@example.org", "pw")
    client.approve_archive({1}, TRASH)
    client.select("INBOX")
    # Act
    client.revoke_archive()
    # Assert
    with pytest.raises(PermissionError):
        client.uid("MOVE", "1", '"Trash"')
    client.logout()


# EOF
