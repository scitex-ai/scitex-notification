"""A small loopback IMAP4rev1 server for the archive tests.

It speaks the subset the archive uses over a real TCP socket, so the real
``imaplib`` client (wrapped by the guard) is exercised end to end. Each
test configures capabilities and folder attributes, and can inspect the
folders and the exact command lines received afterwards.
"""

from __future__ import annotations

import re
import socketserver
import threading
from dataclasses import dataclass, field

import pytest

_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|\([^()]*\)|\S+')


def _unquote(token: str) -> str:
    if len(token) >= 2 and token[0] == token[-1] == '"':
        return token[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return token


def _uids(text: str, known) -> list[int]:
    out = []
    for piece in text.split(","):
        low, _, high = piece.partition(":")
        top = max(known, default=0)
        low = top if low == "*" else int(low)
        high = low if not high else (top if high == "*" else int(high))
        out += [u for u in known if min(low, high) <= u <= max(low, high)]
    return sorted(set(out))


@dataclass
class Message:
    uid: int
    flags: set[str]
    raw: bytes
    internaldate: str = "01-Dec-2026 10:00:00 +0000"


@dataclass
class MailState:
    capabilities: tuple[str, ...] = ("IMAP4rev1", "MOVE", "UIDPLUS", "SPECIAL-USE")
    folders: dict[str, list[Message]] = field(default_factory=dict)
    attributes: dict[str, str] = field(default_factory=dict)
    uidvalidity: str = "1700000000"
    next_uid: dict[str, int] = field(default_factory=dict)
    commands: list[str] = field(default_factory=list)

    def add(self, folder: str, message: Message) -> None:
        self.folders.setdefault(folder, []).append(message)
        self.next_uid[folder] = max(self.next_uid.get(folder, 1), message.uid + 1)

    def uids(self, folder: str) -> list[int]:
        return [m.uid for m in self.folders.get(folder, [])]


class _Handler(socketserver.StreamRequestHandler):
    def send(self, line: str | bytes) -> None:
        data = line if isinstance(line, bytes) else line.encode()
        self.wfile.write(data + b"\r\n")

    def handle(self) -> None:
        state: MailState = self.server.state
        self.selected, self.readonly = None, True
        self.send("* OK loopback IMAP ready")
        while True:
            raw = self.rfile.readline()
            if not raw:
                return
            line = raw.decode().rstrip("\r\n")
            state.commands.append(line)
            tag, _, rest = line.partition(" ")
            verb, _, args = rest.partition(" ")
            handler = getattr(self, "do_" + verb.upper(), None)
            if handler is None:
                self.send(f"{tag} BAD unknown command")
                continue
            if handler(tag, args, state) == "bye":
                return

    def do_CAPABILITY(self, tag, args, state):
        self.send("* CAPABILITY " + " ".join(state.capabilities))
        self.send(f"{tag} OK done")

    def do_LOGIN(self, tag, args, state):
        self.send(f"{tag} OK logged in")

    def do_LOGOUT(self, tag, args, state):
        self.send("* BYE bye")
        self.send(f"{tag} OK done")
        return "bye"

    def do_LIST(self, tag, args, state):
        for name in state.folders:
            attrs = state.attributes.get(name, "\\HasNoChildren")
            self.send(f'* LIST ({attrs}) "/" "{name}"')
        self.send(f"{tag} OK done")

    def _open(self, tag, args, state, readonly):
        name = _unquote(args.strip())
        if name not in state.folders:
            self.send(f"{tag} NO no such mailbox")
            return
        self.selected, self.readonly = name, readonly
        self.send(f"* {len(state.folders[name])} EXISTS")
        self.send(f"* OK [UIDVALIDITY {state.uidvalidity}] ok")
        mode = "READ-ONLY" if readonly else "READ-WRITE"
        self.send(f"{tag} OK [{mode}] opened")

    def do_EXAMINE(self, tag, args, state):
        self._open(tag, args, state, True)

    def do_SELECT(self, tag, args, state):
        self._open(tag, args, state, False)

    def do_EXPUNGE(self, tag, args, state):
        self._expunge(tag, state, None)

    def _expunge(self, tag, state, only):
        box = state.folders[self.selected]
        for index in range(len(box) - 1, -1, -1):
            message = box[index]
            if "\\Deleted" in message.flags and (only is None or message.uid in only):
                del box[index]
                self.send(f"* {index + 1} EXPUNGE")
        self.send(f"{tag} OK expunged")

    def do_UID(self, tag, args, state):
        sub, _, rest = args.partition(" ")
        sub = sub.upper()
        box = state.folders.get(self.selected, [])
        if sub == "SEARCH":
            tokens = rest.split()
            found = _uids(tokens[tokens.index("UID") + 1], [m.uid for m in box])
            self.send("* SEARCH " + " ".join(map(str, found)))
            self.send(f"{tag} OK done")
            return
        uid_text, _, rest = rest.partition(" ")
        chosen = _uids(uid_text, [m.uid for m in box])
        if sub == "FETCH":
            for index, message in enumerate(box):
                if message.uid in chosen:
                    head = message.raw.split(b"\r\n\r\n")[0] + b"\r\n\r\n"
                    flags = " ".join(sorted(message.flags))
                    self.send(
                        f"* {index + 1} FETCH (UID {message.uid} FLAGS ({flags}) "
                        f'INTERNALDATE "{message.internaldate}" '
                        f"BODY[HEADER.FIELDS (MESSAGE-ID)] {{{len(head)}}}"
                    )
                    self.wfile.write(head)
                    self.send(")")
            self.send(f"{tag} OK done")
            return
        if self.readonly:
            self.send(f"{tag} NO mailbox is read-only")
            return
        if sub in ("MOVE", "COPY"):
            target = _unquote(rest.strip())
            if target not in state.folders:
                self.send(f"{tag} NO [TRYCREATE] no such mailbox")
                return
            for message in [m for m in box if m.uid in chosen]:
                new = state.next_uid.get(target, 1)
                state.add(target, Message(new, set(message.flags), message.raw))
            if sub == "MOVE":
                for index in range(len(box) - 1, -1, -1):
                    if box[index].uid in chosen:
                        del box[index]
                        self.send(f"* {index + 1} EXPUNGE")
            self.send(f"{tag} OK done")
        elif sub == "STORE":
            mode, _, flags = rest.partition(" ")
            for message in box:
                if message.uid in chosen and mode.upper().startswith("+FLAGS"):
                    message.flags.update(flags.strip("()").split())
            self.send(f"{tag} OK done")
        elif sub == "EXPUNGE":
            self._expunge(tag, state, set(chosen))
        else:
            self.send(f"{tag} BAD unknown UID command")


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


@pytest.fixture
def imap_server():
    """Yield (host, port, state); the server runs until the test ends."""
    state = MailState()
    server = _Server(("127.0.0.1", 0), _Handler)
    server.state = state
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[0], server.server_address[1], state
    finally:
        server.shutdown()
        server.server_close()


def make_raw(
    uid: int, sender: str = "operator@example.org", subject: str = ""
) -> bytes:
    """A small RFC 5322 message with a stable Message-ID."""
    return (
        f"From: {sender}\r\nTo: agent@example.org\r\n"
        f"Subject: {subject or f'Re: notice {uid}'}\r\n"
        f"Message-ID: <msg-{uid}@example.org>\r\n"
        f"Date: Tue, 01 Dec 2026 10:00:00 +0000\r\n\r\nbody {uid}\r\n"
    ).encode()


# EOF
