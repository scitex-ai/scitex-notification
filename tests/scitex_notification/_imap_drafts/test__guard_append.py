"""The guard's draft allowance: one APPEND into Drafts with \\Draft, nothing else.

Every case runs through the real imaplib client against the loopback
server, so "refused" means the command never reached the wire.
"""

from __future__ import annotations

import pytest

from scitex_notification._imap_archiver import check_imap_command
from scitex_notification._imap_drafts import connect_drafts_imap

RAW = b"From: o@example.org\r\nSubject: x\r\n\r\nbody\r\n"

# (label, call, verb the server would have seen)
WRITE_OPS = [
    ("store", lambda c: c.store("1", "+FLAGS", "(\\Deleted)"), "STORE"),
    ("copy", lambda c: c.copy("1", '"Trash"'), "COPY"),
    ("move", lambda c: c._simple_command("MOVE", "1", '"Trash"'), "MOVE"),
    ("expunge", lambda c: c.expunge(), "EXPUNGE"),
    ("select", lambda c: c.select('"INBOX"'), "SELECT"),
    ("close", lambda c: c.close(), "CLOSE"),
    ("create", lambda c: c.create('"New"'), "CREATE"),
    ("delete", lambda c: c.delete('"Drafts"'), "DELETE"),
    ("rename", lambda c: c.rename('"Drafts"', '"Old"'), "RENAME"),
    ("subscribe", lambda c: c.subscribe('"Drafts"'), "SUBSCRIBE"),
    ("uid-store", lambda c: c.uid("STORE", "1", "+FLAGS", "(\\Deleted)"), "UID STORE"),
    ("uid-copy", lambda c: c.uid("COPY", "1", '"Trash"'), "UID COPY"),
    ("uid-move", lambda c: c.uid("MOVE", "1", '"Trash"'), "UID MOVE"),
    ("uid-expunge", lambda c: c.uid("EXPUNGE", "1"), "UID EXPUNGE"),
    ("fetch-seen", lambda c: c.uid("FETCH", "1", "(BODY[])"), "UID FETCH"),
    (
        "append-inbox",
        lambda c: c.append('"INBOX"', "(\\Draft)", None, RAW),
        "APPEND",
    ),
    (
        "append-trash",
        lambda c: c.append('"Trash"', "(\\Draft)", None, RAW),
        "APPEND",
    ),
    (
        "append-no-draft-flag",
        lambda c: c.append('"Drafts"', "(\\Seen)", None, RAW),
        "APPEND",
    ),
    (
        "append-extra-flag",
        lambda c: c.append('"Drafts"', "(\\Draft \\Deleted)", None, RAW),
        "APPEND",
    ),
    ("append-no-flags", lambda c: c.append('"Drafts"', None, None, RAW), "APPEND"),
]


@pytest.fixture
def approved(mailbox):
    """A logged-in guarded client with the draft allowance open for Drafts."""
    host, port, state = mailbox
    client = connect_drafts_imap(host, port, "owner@example.org", "pw", tls=False)
    client.select('"Drafts"', readonly=True)
    client.approve_draft_append("Drafts")
    yield client, state
    client.revoke_draft_append()
    client.logout()


@pytest.mark.parametrize("label,call,verb", WRITE_OPS, ids=[w[0] for w in WRITE_OPS])
def test_write_ops_are_refused_while_a_draft_append_is_approved(
    approved, label, call, verb
):
    # Arrange
    client, _state = approved
    # Act
    attempt = lambda: call(client)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        attempt()


@pytest.mark.parametrize("label,call,verb", WRITE_OPS, ids=[w[0] for w in WRITE_OPS])
def test_refused_write_ops_never_reach_the_server(approved, label, call, verb):
    # Arrange
    client, state = approved
    # Act
    try:
        call(client)
    except PermissionError:
        pass
    # Assert
    assert verb not in state.verbs()


@pytest.mark.parametrize("label,call,verb", WRITE_OPS, ids=[w[0] for w in WRITE_OPS])
def test_write_ops_are_refused_without_approval(mailbox, label, call, verb):
    # Arrange
    host, port, state = mailbox
    client = connect_drafts_imap(host, port, "owner@example.org", "pw", tls=False)
    client.select('"Drafts"', readonly=True)
    # Act
    attempt = lambda: call(client)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        attempt()


def test_append_to_drafts_is_refused_without_approval(mailbox):
    # Arrange
    host, port, state = mailbox
    client = connect_drafts_imap(host, port, "owner@example.org", "pw", tls=False)
    # Act
    attempt = lambda: client.append('"Drafts"', "(\\Draft)", None, RAW)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        attempt()


def test_approved_append_into_drafts_reaches_the_server(approved):
    # Arrange
    client, state = approved
    # Act
    status, _ = client.append('"Drafts"', "(\\Draft \\Seen)", None, RAW)
    # Assert
    assert (status, len(state.folders["Drafts"])) == ("OK", 1)


def test_approval_allows_only_one_append(approved):
    # Arrange
    client, state = approved
    client.append('"Drafts"', "(\\Draft)", None, RAW)
    # Act
    attempt = lambda: client.append('"Drafts"', "(\\Draft)", None, RAW)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        attempt()


def test_a_refused_append_spends_the_approval(approved):
    # Arrange
    client, state = approved
    try:
        client.append('"INBOX"', "(\\Draft)", None, RAW)
    except PermissionError:
        pass
    # Act
    attempt = lambda: client.append('"Drafts"', "(\\Draft)", None, RAW)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        attempt()


def test_a_refused_append_leaves_no_pending_literal(approved):
    # Arrange
    client, state = approved
    try:
        client.append('"INBOX"', "(\\Draft)", None, RAW)
    except PermissionError:
        pass
    # Act
    status, _ = client.noop()
    # Assert
    assert (status, any("{" in c for c in state.commands)) == ("OK", False)


def test_archive_approval_does_not_open_append():
    # Arrange
    args = ('"Trash"', "(\\Draft)", None)
    # Act
    attempt = lambda: check_imap_command(  # noqa: E731
        "APPEND", *args, approved_uids={1}, destination="Trash"
    )
    # Assert
    with pytest.raises(PermissionError):
        attempt()


def test_draft_approval_does_not_open_archive_commands():
    # Arrange
    args = ("MOVE", "1", '"Drafts"')
    # Act
    attempt = lambda: check_imap_command("UID", *args, append_to="Drafts")  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        attempt()


def test_check_accepts_quoted_mailbox_bytes():
    # Arrange
    args = (b'"Drafts"', b"(\\Draft \\Seen)", None)
    # Act
    result = check_imap_command("APPEND", *args, append_to="Drafts")
    # Assert
    assert result is None


# EOF
