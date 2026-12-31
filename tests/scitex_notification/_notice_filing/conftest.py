"""Loopback IMAP fixtures for the notice-filing tests.

The archive tests' server (a real TCP socket, the real ``imaplib`` client)
with one addition: ``UID SEARCH ... FROM "<address>"``, which filing uses to
find the notices in INBOX.
"""

from __future__ import annotations

import datetime as dt
import threading

import pytest

from scitex_notification._imap_archiver import GuardedIMAP4
from scitex_notification._notice_filing import FilingConfig, file_notices
from tests.scitex_notification._imap_archiver.conftest import (
    MailState,
    Message,
    _Handler,
    _Server,
)

OWNER = "owner@example.org"
SENDER = "agent@example.org"
PARENT = "Agents inbox"
ARRIVED = "06-Dec-2026 09:00:00 +0000"
NOW = dt.datetime(2026, 12, 6, 10, 0, tzinfo=dt.timezone.utc)
CONFIG = FilingConfig(
    enabled=True,
    default_folder="scitex ecosystem",
    agents={"office": "office", "affairs": "affairs"},
)


class _FilingHandler(_Handler):
    def do_UID(self, tag, args, state):
        sub, _, rest = args.partition(" ")
        tokens = rest.split()
        if sub.upper() != "SEARCH" or "FROM" not in tokens:
            return super().do_UID(tag, args, state)
        address = tokens[tokens.index("FROM") + 1].strip('"').encode()
        box = state.folders.get(self.selected, [])
        found = [
            m.uid
            for m in box
            if address in m.raw.split(b"\r\n\r\n")[0] and "\\Deleted" not in m.flags
        ]
        self.send("* SEARCH " + " ".join(map(str, found)))
        self.send(f"{tag} OK done")


@pytest.fixture
def imap_server():
    """Yield (host, port, state); the server runs until the test ends."""
    state = MailState()
    server = _Server(("127.0.0.1", 0), _FilingHandler)
    server.state = state
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[0], server.server_address[1], state
    finally:
        server.shutdown()
        server.server_close()


def notice(
    uid: int,
    agent: str = "office",
    subject: str = "",
    sender: str = SENDER,
    to: str = OWNER,
    extra: str = "",
) -> bytes:
    """A delivered agent notice as it sits in the owner's INBOX."""
    name = f"SciTeX Agent ({agent})" if agent else "SciTeX Agent"
    subject = subject or f"[SciTeX-{agent}] DONE: item {uid}"
    return (
        f'From: "{name}" <{sender}>\r\nTo: {to}\r\n{extra}'
        f"Subject: {subject}\r\n"
        f"Message-ID: <notice-{uid}@example.org>\r\n"
        f"Date: Sun, 06 Dec 2026 09:00:00 +0000\r\n\r\nbody {uid}\r\n"
    ).encode()


def seed(state, capabilities=("IMAP4rev1", "MOVE", "UIDPLUS", "SPECIAL-USE")):
    """INBOX with notices and other mail; the parent folder and its subfolders.

    UID 1 office (unread), 2 affairs (read), 3 an agent the knob does not name,
    4 the same display name from a stranger's address, 5 a notice that also
    names the protected keeper address, 6 a notice addressed to someone else.
    """
    state.capabilities = capabilities
    state.folders = {
        "INBOX": [],
        "Trash": [],
        "Other": [],
        PARENT: [],
        f"{PARENT}/office": [],
        f"{PARENT}/affairs": [],
        f"{PARENT}/scitex ecosystem": [],
    }
    state.attributes = {"Trash": "\\HasNoChildren \\Trash"}
    for uid, raw, flags in (
        (1, notice(1, "office"), ()),
        (2, notice(2, "affairs"), ("\\Seen",)),
        (3, notice(3, "hub-07"), ()),
        (4, notice(4, "office", sender="stranger@example.org"), ()),
        (5, notice(5, "office", extra="Cc: keeper@scitex.ai\r\n"), ()),
        (6, notice(6, "office", to="someone@example.org"), ()),
    ):
        state.add("INBOX", Message(uid, set(flags), raw, ARRIVED))


def connect(server):
    host, port, _ = server
    client = GuardedIMAP4(host, port)
    client.login(OWNER, "pw")
    return client


def run(server, tmp_path, config=CONFIG, **overrides):
    """One filing run against the loopback server; logs out afterwards."""
    client = connect(server)
    options = dict(
        parent=PARENT,
        sender=SENDER,
        owner=OWNER,
        log_path=tmp_path / "logs" / "filing.jsonl",
        now=NOW,
    )
    options.update(overrides)
    try:
        return file_notices(client, config, **options)
    finally:
        client.logout()


# EOF
