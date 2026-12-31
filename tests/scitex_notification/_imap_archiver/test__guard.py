"""The IMAP guard: read-only by default, a narrow archive allowance on approval."""

from __future__ import annotations

import shutil
import socket
import ssl
import subprocess
import threading

import pytest

from scitex_notification._imap_archiver import (
    GuardedIMAP4,
    GuardedIMAP4_SSL,
    check_imap_command,
)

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
    ("UID", "FETCH", "1", "(BINARY[1])"),
]


@pytest.mark.parametrize("control", ["\r", "\n", "\x00", "\x1f", "\x7f"])
@pytest.mark.parametrize(
    "command",
    [
        ("EXAMINE", '"INBOX{}"'),
        ("EXAMINE", b'"INBOX{}"'),
        ("LIST", '""', "*{}"),
        ("UID", "FETCH", "1", "(FLAGS{})"),
        ("UID", "SEARCH", None, "ALL{}"),
        ("NOOP{}",),
    ],
)
def test_an_argument_is_one_line_of_plain_text(command, control):
    # Arrange
    name, *args = (
        part.replace(b"{}", control.encode())
        if isinstance(part, bytes)
        else part and part.replace("{}", control)
        for part in command
    )
    # Act
    call = lambda: check_imap_command(name, *args)  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        call()


def test_an_approved_folder_is_one_line_of_plain_text_too():
    # Arrange
    folder = "INBOX/a\r\nb"
    # Act
    call = lambda: check_imap_command(  # noqa: E731
        "SELECT", f'"{folder}"', select_only=folder, keywords=["a_tag"]
    )
    # Assert
    with pytest.raises(PermissionError):
        call()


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


FOLDER = "Agents inbox/office"

MOVE_ONLY_REFUSED = [
    ("UID", "COPY", "3", '"Agents inbox/office"'),
    ("UID", "STORE", "3", "+FLAGS.SILENT", "(\\Deleted)"),
    ("UID", "EXPUNGE", "3"),
    ("UID", "MOVE", "9", '"Agents inbox/office"'),
    ("UID", "MOVE", "3", '"Trash"'),
    ("UID", "MOVE", "3", '"Agents inbox"'),
    ("UID", "MOVE", "1:*", '"Agents inbox/office"'),
    ("MOVE", "3", '"Agents inbox/office"'),
    ("EXPUNGE",),
    ("CLOSE",),
    ("STORE", "3", "+FLAGS", "(\\Deleted)"),
    ("APPEND", '"Agents inbox/office"', "(\\Seen)", "", "x"),
    ("CREATE", '"Agents inbox/new"'),
    ("DELETE", '"Agents inbox/office"'),
    ("RENAME", '"Agents inbox/office"', '"x"'),
    ("UID", "FETCH", "3", "(BODY[])"),
]


@pytest.mark.parametrize("command", MOVE_ONLY_REFUSED)
def test_move_only_approval_refuses_everything_but_its_move(command):
    # Arrange
    name, *args = command
    # Act
    call = lambda: check_imap_command(  # noqa: E731
        name, *args, approved_uids={3, 4}, destination=FOLDER, move_only=True
    )
    # Assert
    with pytest.raises(PermissionError):
        call()


@pytest.mark.parametrize(
    "command",
    [
        ("SELECT", "INBOX"),
        ("UID", "MOVE", "3,4", '"Agents inbox/office"'),
        ("UID", "SEARCH", None, "FROM", '"agent@example.org"'),
        ("UID", "FETCH", "3", "(UID FLAGS BODY.PEEK[HEADER.FIELDS (FROM)])"),
    ],
)
def test_move_only_approval_allows_its_move_and_reads(command):
    # Arrange
    name, *args = command
    # Act
    result = check_imap_command(
        name, *args, approved_uids={3, 4}, destination=FOLDER, move_only=True
    )
    # Assert
    assert result is None


def test_approve_move_refuses_uid_store_on_the_client(imap_server):
    # Arrange
    host, port, state = imap_server
    state.folders["INBOX"] = []
    client = GuardedIMAP4(host, port)
    client.login("owner@example.org", "pw")
    client.approve_move({1}, FOLDER)
    client.select("INBOX")
    # Act
    call = lambda: client.uid("STORE", "1", "+FLAGS.SILENT", "(\\Deleted)")  # noqa: E731
    # Assert
    with pytest.raises(PermissionError):
        call()


def test_approve_archive_after_approve_move_restores_the_archive_set(imap_server):
    # Arrange
    host, port, state = imap_server
    state.folders["INBOX"] = []
    client = GuardedIMAP4(host, port)
    client.login("owner@example.org", "pw")
    client.approve_move({1}, FOLDER)
    # Act
    client.approve_archive({1}, TRASH)
    # Assert
    assert client._move_only is False


# EOF


@pytest.fixture
def self_signed_imap(tmp_path):
    """Local server with a self-signed certificate; yields (port, received, thread)."""
    if shutil.which("openssl") is None:
        pytest.skip("openssl is needed to make the local server's TLS certificate")
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
         "-keyout", str(key), "-out", str(cert)],
        check=True, capture_output=True,
    )
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(cert, key)
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(15)
    received = []

    def run():
        try:
            conn, _ = listener.accept()
            conn.settimeout(10)
            conn = context.wrap_socket(conn, server_side=True)
            conn.sendall(b"* OK local\r\n")
            received.append(conn.recv(1024))
        except (OSError, IndexError):
            pass  # the client refused the certificate

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    yield listener.getsockname()[1], received, thread
    listener.close()


def test_imap_ssl_refuses_a_self_signed_server_before_any_command(self_signed_imap):
    # Arrange
    port, received, thread = self_signed_imap
    # Act
    try:
        GuardedIMAP4_SSL("127.0.0.1", port, timeout=10)
        refused = False
    except ssl.SSLCertVerificationError:
        refused = True
    thread.join(timeout=10)
    # Assert
    assert (refused, b"".join(received)) == (True, b"")
