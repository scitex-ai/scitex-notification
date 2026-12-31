"""A small loopback IMAP4rev1 server for the drafts tests.

It speaks the subset drafts use (CAPABILITY, LOGIN, LIST, EXAMINE, SELECT,
APPEND with a literal, UID SEARCH HEADER / UID, UID FETCH of header fields
or the whole message, UID MOVE / COPY / STORE / EXPUNGE, EXPUNGE) over a
real TCP socket, so the real ``imaplib`` client wrapped by the guard is exercised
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
    internaldate: str = "01-Dec-2026 10:00:00 +0900"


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
    # Called with the state when a folder is opened with SELECT (a test can
    # change a message between its inspection and the move).
    on_select: object = None
    # Applied to the bytes of an APPEND before they are stored (a server
    # that does not keep a message as it was sent).
    append_transform: object = None
    refuse_move: bool = False
    # UIDs a FETCH says nothing about (a server that leaves a message out).
    silent_uids: set[int] = field(default_factory=set)
    # Applied to the bytes a MOVE or COPY writes (a server that alters them).
    move_transform: object = None
    # Write FLAGS and INTERNALDATE after the literal, as some servers do.
    metadata_after_literal: bool = False

    def add(self, folder: str, raw: bytes, flags=(), internaldate=None) -> int:
        uid = self.next_uid.get(folder, 1)
        message = Message(uid, set(flags), raw)
        if internaldate:
            message.internaldate = internaldate
        self.folders.setdefault(folder, []).append(message)
        self.next_uid[folder] = uid + 1
        return uid

    def uids(self, folder: str) -> list[int]:
        return [m.uid for m in self.folders.get(folder, [])]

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
        self.selected, self.readonly = None, True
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
        self.selected, self.readonly = name, True
        self.send(f"* {len(state.folders[name])} EXISTS")
        self.send(f"* OK [UIDVALIDITY {state.uidvalidity}] ok")
        self.send(f"{tag} OK [READ-ONLY] opened")

    def do_SELECT(self, tag, args, state):
        name = _unquote(args.strip())
        if name not in state.folders:
            self.send(f"{tag} NO no such mailbox")
            return
        if state.on_select is not None:
            state.on_select(state)
        self.selected, self.readonly = name, False
        self.send(f"* {len(state.folders[name])} EXISTS")
        self.send(f"* OK [UIDVALIDITY {state.uidvalidity}] ok")
        self.send(f"{tag} OK [READ-WRITE] opened")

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
        flags, internaldate = [], None
        for token in tokens[1:]:
            if token.startswith("("):
                flags = token.strip("()").split()
            elif token.startswith('"'):
                internaldate = _unquote(token)
        if state.refuse_append or folder not in state.folders:
            self.send(f"{tag} NO [TRYCREATE] refused")
            return
        if state.append_transform is not None:
            data = state.append_transform(data)
        uid = state.add(folder, data, flags, internaldate)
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
            if upper[:1] == ["UID"]:
                found = [m.uid for m in box if str(m.uid) == tokens[1]]
                self.send("* SEARCH " + " ".join(map(str, found)))
                self.send(f"{tag} OK done")
                return
            if upper == ["ALL"]:
                self.send("* SEARCH " + " ".join(str(m.uid) for m in box))
                self.send(f"{tag} OK done")
                return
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
            wanted -= state.silent_uids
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
            if "INTERNALDATE" in rest:
                for index, message in enumerate(box):
                    if message.uid not in wanted:
                        continue
                    part, label = message.raw, "BODY[]"
                    if "BODY.PEEK[HEADER]" in rest:
                        part = message.raw.split(b"\r\n\r\n")[0] + b"\r\n\r\n"
                        label = "BODY[HEADER]"
                    meta = (
                        f"FLAGS ({' '.join(sorted(message.flags))}) "
                        f'INTERNALDATE "{message.internaldate}" '
                        f"RFC822.SIZE {len(message.raw)}"
                    )
                    lead = "" if state.metadata_after_literal else meta + " "
                    self.send(
                        f"* {index + 1} FETCH (UID {message.uid} {lead}"
                        f"{label} {{{len(part)}}}"
                    )
                    self.wfile.write(part)
                    self.send(f" {meta})" if state.metadata_after_literal else ")")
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
        self._write(tag, sub.upper(), tokens, box, state)

    def _write(self, tag, sub, tokens, box, state):
        """UID MOVE / COPY / STORE / EXPUNGE on the folder opened with SELECT."""
        if sub not in ("MOVE", "COPY", "STORE", "EXPUNGE"):
            self.send(f"{tag} BAD unknown UID command")
            return
        if self.readonly:
            self.send(f"{tag} NO mailbox is read-only")
            return
        chosen = {int(piece) for piece in tokens[0].split(",")}
        if sub in ("MOVE", "COPY"):
            target = _unquote(tokens[1])
            if target not in state.folders or state.refuse_move:
                self.send(f"{tag} NO [TRYCREATE] refused")
                return
            for message in [m for m in box if m.uid in chosen]:
                raw = message.raw
                if state.move_transform is not None:
                    raw = state.move_transform(raw)
                state.add(target, raw, message.flags, message.internaldate)
            if sub == "MOVE":
                for index in range(len(box) - 1, -1, -1):
                    if box[index].uid in chosen:
                        del box[index]
                        self.send(f"* {index + 1} EXPUNGE")
            self.send(f"{tag} OK done")
        elif sub == "STORE":
            for message in box:
                if message.uid in chosen and tokens[1].upper().startswith("+FLAGS"):
                    message.flags.update(tokens[2].strip("()").split())
            self.send(f"{tag} OK done")
        else:
            self._expunge(tag, state, chosen)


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
    """A server with INBOX and SPECIAL-USE Drafts, Sent and Trash folders."""
    host, port, state = imap_server
    state.folders.update({"INBOX": [], "Drafts": [], "Sent": [], "Trash": []})
    state.attributes.update(
        {
            "Drafts": "\\HasNoChildren \\Drafts",
            "Sent": "\\HasNoChildren \\Sent",
            "Trash": "\\HasNoChildren \\Trash",
        }
    )
    state.add(
        "INBOX",
        b"From: a@example.org\r\nTo: me@example.org\r\nSubject: hello\r\n"
        b"Message-ID: <inbox-1@example.org>\r\n\r\nhi\r\n",
        {"\\Seen"},
    )
    return host, port, state


# A message as Thunderbird stores one scheduled with Send Later: folded
# headers, an RFC 2047 name, 8-bit text and an attachment.
QUEUED = (
    b"Message-ID: <queued-1@example.org>\r\n"
    b"Date: Sun, 6 Dec 2026 10:00:00 +0900\r\n"
    b"MIME-Version: 1.0\r\n"
    b"User-Agent: Mozilla Thunderbird\r\n"
    b"From: Owner <owner@example.org>\r\n"
    b"To: =?UTF-8?B?5bGx5Y+jIOanmA==?= <bob@example.org>,\r\n"
    b" carol@example.org\r\n"
    b"Subject: =?UTF-8?B?6KaL56mN?=\r\n"
    b"X-Mozilla-Draft-Info: internal/draft; vcard=0; receipt=0; DSN=0;\r\n"
    b" uuencode=0; attachmentreminder=0; deliveryformat=0\r\n"
    b"X-Identity-Key: id1\r\n"
    b"X-Account-Key: account1\r\n"
    b"X-Send-Later-Uuid: 5a4b3c2d-0000-4000-8000-000000000001\r\n"
    b"X-Send-Later-At: Mon, 7 Dec 2026 08:30:00 +0900\r\n"
    b"X-Send-Later-Recur: none\r\n"
    b'Content-Type: multipart/mixed; boundary="b1"\r\n'
    b"\r\n"
    b"--b1\r\n"
    b"Content-Type: text/plain; charset=UTF-8\r\n"
    b"Content-Transfer-Encoding: 8bit\r\n"
    b"\r\n"
    b"\xe3\x81\x8a\xe4\xb8\x96\xe8\xa9\xb1\xe3\x81\xab\xe3\x81\xaa\xe3\x82\x8a"
    b"\xe3\x81\xbe\xe3\x81\x99\xe3\x80\x82\r\n"
    b"\r\n"
    b"Cc: this line is body text, not a header\r\n"
    b"--b1\r\n"
    b'Content-Type: application/pdf; name="q.pdf"\r\n'
    b"Content-Transfer-Encoding: base64\r\n"
    b'Content-Disposition: attachment; filename="q.pdf"\r\n'
    b"\r\n"
    b"JVBERi0xLjQKJcfsj6IK\r\n"
    b"--b1--\r\n"
)
QUEUED_DATE = "05-Dec-2026 21:14:03 +0900"
# An unscheduled draft that already has a (folded) Cc header.
PLAIN = (
    b"Message-ID: <plain-1@example.org>\r\n"
    b"From: Owner <owner@example.org>\r\n"
    b"To: alice@example.org\r\n"
    b"CC: old-one@example.org,\r\n"
    b" Old Two <old-two@example.org>\r\n"
    b"Subject: plain\r\n"
    b"X-Mozilla-Draft-Info: internal/draft; vcard=0\r\n"
    b"\r\n"
    b"hello\r\n"
)


def keeper_draft(header: str = "To") -> bytes:
    """A draft that names the protected keeper address in ``header``."""
    lines = {"From": "owner@example.org", "To": "x@example.org"}
    lines[header] = "keeper@scitex.ai"
    head = "".join(f"{name}: {value}\r\n" for name, value in lines.items())
    return (
        f"Message-ID: <keeper-{header.lower()}@example.org>\r\n{head}"
        "Subject: code\r\n\r\n123456\r\n"
    ).encode()


@pytest.fixture
def drafts_box(mailbox):
    """Drafts: PLAIN (UID 1) and a keeper draft (UID 2); Send Later: QUEUED (UID 1).

    The server offers MOVE and UIDPLUS. Returns (host, port, state).
    """
    host, port, state = mailbox
    state.capabilities = ("IMAP4rev1", "MOVE", "UIDPLUS", "SPECIAL-USE")
    state.folders["Drafts/Send Later"] = []
    state.folders["Sent"] = []
    state.add("Drafts", PLAIN, {"\\Draft", "\\Seen"})
    state.add("Drafts", keeper_draft(), {"\\Draft"})
    state.add("Drafts/Send Later", QUEUED, {"\\Draft", "\\Seen"}, QUEUED_DATE)
    return host, port, state


# EOF
