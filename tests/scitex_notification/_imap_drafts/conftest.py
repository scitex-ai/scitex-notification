"""A small loopback IMAP4rev1 server for the drafts tests.

It speaks the subset drafts use (CAPABILITY, LOGIN, LIST, EXAMINE, APPEND
with a literal, UID SEARCH HEADER, UID FETCH of header fields) over a real
TCP socket, so the real ``imaplib`` client wrapped by the guard is exercised
end to end. Every command line it receives is recorded, so a test can prove
a refused command never reached the wire. Any verb it does not implement is
recorded too and answered ``BAD``.
"""

from __future__ import annotations

import email
import re
import socketserver
import threading
from dataclasses import dataclass, field

import pytest

_LITERAL = re.compile(r"\{(\d+)\}$")
_TOKENS = re.compile(r'"(?:[^"\\]|\\.)*"|\([^)]*\)|\S+')


def _unquote(token: str) -> str:
    if len(token) >= 2 and token[0] == token[-1] == '"':
        return token[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return token


@dataclass
class Message:
    uid: int
    flags: set[str]
    raw: bytes


@dataclass
class MailState:
    capabilities: tuple[str, ...] = ("IMAP4rev1", "UIDPLUS", "SPECIAL-USE")
    folders: dict[str, list[Message]] = field(default_factory=dict)
    attributes: dict[str, str] = field(default_factory=dict)
    uidvalidity: str = "1700000000"
    next_uid: dict[str, int] = field(default_factory=dict)
    commands: list[str] = field(default_factory=list)
    refuse_append: bool = False
    delimiter: str = "/"
    refuse_examine: set[str] = field(default_factory=set)
    unsubscribed: set[str] = field(default_factory=set)

    def add(self, folder: str, raw: bytes, flags=()) -> int:
        uid = self.next_uid.get(folder, 1)
        self.folders.setdefault(folder, []).append(Message(uid, set(flags), raw))
        self.next_uid[folder] = uid + 1
        return uid

    def verbs(self) -> list[str]:
        """Upper-case verbs received (UID sub-commands as 'UID X')."""
        out = []
        for line in self.commands:
            parts = line.split(" ")
            if len(parts) < 2:
                continue
            verb = parts[1].upper()
            if verb == "UID" and len(parts) > 2:
                verb += " " + parts[2].upper()
            out.append(verb)
        return out


class _Handler(socketserver.StreamRequestHandler):
    def send(self, line: str | bytes) -> None:
        data = line if isinstance(line, bytes) else line.encode()
        self.wfile.write(data + b"\r\n")

    def handle(self) -> None:
        state: MailState = self.server.state
        self.selected = None
        self.send("* OK loopback IMAP ready")
        while True:
            raw = self.rfile.readline()
            if not raw:
                return
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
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

    def do_NOOP(self, tag, args, state):
        self.send(f"{tag} OK noop")

    def do_LOGIN(self, tag, args, state):
        self.send(f"{tag} OK logged in")

    def do_LOGOUT(self, tag, args, state):
        self.send("* BYE bye")
        self.send(f"{tag} OK done")
        return "bye"

    def do_LIST(self, tag, args, state):
        for name in state.folders:
            attrs = state.attributes.get(name, "\\HasNoChildren")
            self.send(f'* LIST ({attrs}) "{state.delimiter}" "{name}"')
        self.send(f"{tag} OK done")

    def do_LSUB(self, tag, args, state):
        for name in state.folders:
            if name not in state.unsubscribed:
                self.send(f'* LSUB () "{state.delimiter}" "{name}"')
        self.send(f"{tag} OK done")

    def do_EXAMINE(self, tag, args, state):
        name = _unquote(args.strip())
        if name not in state.folders or name in state.refuse_examine:
            self.send(f"{tag} NO no such mailbox")
            return
        self.selected = name
        self.send(f"* {len(state.folders[name])} EXISTS")
        self.send(f"* OK [UIDVALIDITY {state.uidvalidity}] ok")
        self.send(f"{tag} OK [READ-ONLY] opened")

    def do_APPEND(self, tag, args, state):
        match = _LITERAL.search(args)
        if not match:
            self.send(f"{tag} BAD literal expected")
            return
        self.send("+ Ready for literal data")
        data = self.rfile.read(int(match.group(1)))
        self.rfile.readline()  # CRLF after the literal
        tokens = _TOKENS.findall(args[: match.start()])
        folder = _unquote(tokens[0])
        flags = tokens[1].strip("()").split() if len(tokens) > 1 else []
        if state.refuse_append or folder not in state.folders:
            self.send(f"{tag} NO [TRYCREATE] refused")
            return
        uid = state.add(folder, data, flags)
        if "UIDPLUS" in state.capabilities:
            self.send(f"{tag} OK [APPENDUID {state.uidvalidity} {uid}] appended")
        else:
            self.send(f"{tag} OK appended")

    def _matches(self, message: Message, header: str, value: str) -> bool:
        parsed = email.message_from_bytes(message.raw)
        found = parsed.get_all(header) or []
        return any(value.lower() in str(v).lower() for v in found)

    def do_UID(self, tag, args, state):
        sub, _, rest = args.partition(" ")
        box = state.folders.get(self.selected, [])
        tokens = _TOKENS.findall(rest)
        if sub.upper() == "SEARCH":
            upper = [t.upper() for t in tokens]
            if "HEADER" not in upper:
                self.send(f"{tag} BAD only SEARCH HEADER is implemented")
                return
            index = upper.index("HEADER")
            header, value = tokens[index + 1], _unquote(tokens[index + 2])
            found = [m.uid for m in box if self._matches(m, header, value)]
            self.send("* SEARCH " + " ".join(map(str, found)))
            self.send(f"{tag} OK done")
            return
        if sub.upper() == "FETCH":
            wanted = set()
            for piece in tokens[0].split(","):
                low, _, high = piece.partition(":")
                wanted.update(range(int(low), int(high or low) + 1))
            whole = re.search(r"BODY\.PEEK\[\]<0\.(\d+)>", rest)
            if whole:
                for index, message in enumerate(box):
                    if message.uid not in wanted:
                        continue
                    part = message.raw[: int(whole.group(1))]
                    self.send(
                        f"* {index + 1} FETCH (UID {message.uid} RFC822.SIZE "
                        f"{len(message.raw)} BODY[]<0> {{{len(part)}}}"
                    )
                    self.wfile.write(part)
                    self.send(")")
                self.send(f"{tag} OK done")
                return
            fields = re.search(r"HEADER\.FIELDS \(([^)]*)\)", rest)
            names = fields.group(1).split() if fields else []
            for index, message in enumerate(box):
                if message.uid not in wanted:
                    continue
                parsed = email.message_from_bytes(message.raw)
                head = (
                    "".join(
                        f"{k}: {v}\r\n"
                        for k, v in parsed.items()
                        if k.upper() in {n.upper() for n in names}
                    ).encode()
                    + b"\r\n"
                )
                self.send(
                    f"* {index + 1} FETCH (UID {message.uid} BODY[HEADER.FIELDS "
                    f"({' '.join(names)})] {{{len(head)}}}"
                )
                self.wfile.write(head)
                self.send(")")
            self.send(f"{tag} OK done")
            return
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


@pytest.fixture
def mailbox(imap_server):
    """A server with INBOX, a SPECIAL-USE Drafts folder and a Trash folder."""
    host, port, state = imap_server
    state.folders.update({"INBOX": [], "Drafts": [], "Trash": []})
    state.attributes.update(
        {"Drafts": "\\HasNoChildren \\Drafts", "Trash": "\\HasNoChildren \\Trash"}
    )
    state.add(
        "INBOX",
        b"From: a@example.org\r\nTo: me@example.org\r\nSubject: hello\r\n"
        b"Message-ID: <inbox-1@example.org>\r\n\r\nhi\r\n",
        {"\\Seen"},
    )
    return host, port, state


# EOF
