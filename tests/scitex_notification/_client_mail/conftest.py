"""A real IMAP server over TLS on localhost, and a mailbox with one case in it.

The server answers what the reader sends (LIST, EXAMINE, UID SEARCH, UID
FETCH) from its own copy of the mails and really carries out what it must
never be asked for (SELECT, UID STORE, a BODY[] fetch that sets ``\\Seen``), so
a test can see that no flag changed because no such command arrived.
"""

from __future__ import annotations

import datetime as dt
import re
import shutil
import socketserver
import ssl
import subprocess
import threading
from dataclasses import dataclass, field
from email.utils import getaddresses

import pytest
from click.testing import CliRunner

SERVER = "mail.example.org"
OWNER = "owner@example.org"
CLIENT = "contact@client.example.com"
PASSWORD = "unique-secret-value"
ENV = "SCITEX_NOTIFICATION_CLIENT_MAIL_"


@dataclass
class Mail:
    uid: int
    raw: bytes
    flags: set[str] = field(default_factory=set)
    date: str = "10-Dec-2026 10:00:00 +0000"


@dataclass
class State:
    folders: dict[str, list[Mail]] = field(default_factory=dict)
    attributes: dict[str, str] = field(default_factory=dict)
    commands: list[str] = field(default_factory=list)
    broken: set[str] = field(default_factory=set)
    refuse_login: bool = False
    odd_folder_line: str = ""
    lose_bodies: bool = False

    def add(self, folder: str, raw: bytes, **kwargs) -> Mail:
        box = self.folders.setdefault(folder, [])
        mail = Mail(len(box) + 1, raw, **kwargs)
        box.append(mail)
        return mail

    def flags(self) -> list[set[str]]:
        return [set(m.flags) for box in self.folders.values() for m in box]


def _name(token: str) -> str:
    return token.strip().strip('"')


def _from_matches(raw: bytes, text: str) -> bool:
    head = raw.split(b"\r\n\r\n")[0].decode("utf-8", "replace")
    return any(
        text.lower() in line.lower()
        for line in re.sub(r"\r\n[ \t]", " ", head).split("\r\n")
        if line.lower().startswith("from:")
    )


def _fields(raw: bytes, wanted: set[str]) -> bytes:
    head = raw.split(b"\r\n\r\n")[0] + b"\r\n"
    found = re.findall(rb"[^\r\n]+\r\n(?:[ \t][^\r\n]*\r\n)*", head)
    return (
        b"".join(f for f in found if f.split(b":")[0].decode().upper() in wanted)
        + b"\r\n"
    )


class _Handler(socketserver.StreamRequestHandler):
    def setup(self):
        self.request = self.server.context.wrap_socket(self.request, server_side=True)
        super().setup()

    def send(self, line: str) -> None:
        self.wfile.write(line.encode() + b"\r\n")

    def handle(self) -> None:
        state: State = self.server.state
        folder, writable = None, False
        self.send("* OK ready")
        while raw := self.rfile.readline():
            line = raw.decode().rstrip("\r\n")
            tag, verb, args = (line.split(" ", 2) + [""])[:3]
            verb = verb.upper()
            state.commands.append(f"{verb} {args}" if verb != "LOGIN" else verb)
            if verb == "LOGIN" and state.refuse_login:
                self.send(f"{tag} NO wrong: {args}")  # quotes what it was sent
                continue
            if verb == "LIST":
                if state.odd_folder_line:
                    self.send(f"* LIST {state.odd_folder_line}")
                for name in state.folders:
                    attributes = state.attributes.get(name, "\\HasNoChildren")
                    self.send(f'* LIST ({attributes}) "/" "{name}"')
            elif verb in ("EXAMINE", "SELECT"):
                folder, writable = _name(args), verb == "SELECT"
                if folder not in state.folders or folder in state.broken:
                    self.send(f"{tag} NO cannot open")
                    continue
                self.send(f"* {len(state.folders[folder])} EXISTS")
                self.send("* OK [UIDVALIDITY 1700000000] ok")
            elif verb == "UID":
                self._uid(args, state.folders[folder], writable)
            elif verb == "LOGOUT":
                self.send("* BYE bye")
            elif verb not in ("CAPABILITY", "LOGIN"):
                self.send(f"{tag} BAD unknown")
                continue
            if verb == "CAPABILITY":
                self.send("* CAPABILITY IMAP4rev1 SPECIAL-USE")
            self.send(f"{tag} OK done")
            if verb == "LOGOUT":
                return

    def _uid(self, args: str, box: list[Mail], writable: bool) -> None:
        sub, _, rest = args.partition(" ")
        if sub.upper() == "SEARCH":
            match = re.fullmatch(r'SINCE (\S+) FROM "([^"]+)"', rest)
            since = dt.datetime.strptime(match[1], "%d-%b-%Y").date()
            found = [
                m.uid
                for m in box
                if dt.datetime.strptime(m.date, "%d-%b-%Y %H:%M:%S %z").date() >= since
                and _from_matches(m.raw, match[2])
            ]
            self.send("* SEARCH " + " ".join(map(str, found)))
            return
        uids, _, items = rest.partition(" ")
        chosen = [m for m in box if str(m.uid) in uids.split(",")]
        if self.server.state.lose_bodies and items == "(UID BODY.PEEK[])":
            return
        for mail in chosen:
            if sub.upper() == "STORE" and writable:
                mail.flags.update(re.findall(r"\\\w+", items))
            if sub.upper() != "FETCH":
                continue
            names = re.search(r"HEADER\.FIELDS \(([^)]*)\)", items)
            data = _fields(mail.raw, set(names[1].split())) if names else mail.raw
            if "PEEK" not in items and writable:
                mail.flags.add("\\Seen")
            self.send(
                f"* {mail.uid} FETCH (UID {mail.uid} RFC822.SIZE {len(mail.raw)} "
                f'INTERNALDATE "{mail.date}" BODY[] {{{len(data)}}}'
            )
            self.wfile.write(data)
            self.send(")")


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def handle_error(self, request, client_address):
        """A client that hangs up early is no news."""


@pytest.fixture(scope="session")
def certificate(tmp_path_factory):
    if shutil.which("openssl") is None:
        pytest.skip("openssl is needed to make the local server's TLS certificate")
    folder = tmp_path_factory.mktemp("tls")
    cert, key = folder / "cert.pem", folder / "key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        capture_output=True,
    )
    return cert, key


@pytest.fixture
def imap(certificate):
    """(port, state) of a running server with empty INBOX, Archive and Trash."""
    state = State(
        folders={"INBOX": [], "Archive": [], "Deleted": [], "Work": []},
        attributes={
            "Archive": "\\Archive",
            "Deleted": "\\HasNoChildren \\Trash",
            "Work": "\\Noselect",
        },
    )
    server = _Server(("127.0.0.1", 0), _Handler)
    server.state = state
    server.context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    server.context.load_cert_chain(*certificate)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_address[1], state
    finally:
        server.shutdown()
        server.server_close()


def results(sender: str, dmarc="pass", dkim="pass", server=SERVER) -> str:
    domain = getaddresses([sender])[0][1].rsplit("@", 1)[-1]
    return (
        f"Authentication-Results: {server};\r\n\tspf=pass smtp.mailfrom=x@{domain};\r\n"
        f"\tdkim={dkim} header.d={domain}; dmarc={dmarc} header.from={domain}\r\n"
        f"Received: from out.example.net (out.example.net [192.0.2.1])\r\n"
        f"\tby {SERVER} with ESMTPS id 1; Thu, 10 Dec 2026 10:00:00 +0000\r\n"
    )


def make(
    subject="[R-0001] question",
    sender=CLIENT,
    body="hello",
    mid="m1",
    auth=None,
    extra="",
    kind='Content-Type: text/plain; charset="utf-8"\r\n',
) -> bytes:
    """One message as the server stores it, results of the own server on top."""
    top = results(sender) if auth is None else auth
    return (
        f"{top}From: {sender}\r\nTo: {OWNER}\r\nSubject: {subject}\r\n"
        f"Message-ID: <{mid}@client.example.com>\r\n{extra}"
        f"Date: Thu, 10 Dec 2026 10:00:00 +0000\r\nMIME-Version: 1.0\r\n{kind}\r\n"
        f"{body}\r\n"
    ).encode()


SETTINGS = """\
agents:
  agent-1:
    case-1:
      mailbox: owner@example.org
      since: 2026-12-01
      subject_words: ["R-0001", "Network test"]
      addresses:
        - {address: contact@client.example.com, source: "mail of 2026-12-01"}
      domains: [client.example.com]
      save_to: SAVE
  agent-2:
    case-2:
      mailbox: owner@example.org
      since: 2026-12-01
      subject_words: ["R-0002"]
      addresses: [other@second.example.com]
"""


@pytest.fixture
def desk(imap, certificate, tmp_path):
    """What an agent has: a command line; plus the server's state to look at."""
    port, state = imap
    config = tmp_path / "client-mail.yaml"
    config.write_text(SETTINGS.replace("SAVE", str(tmp_path / "saved")))
    config.chmod(0o600)

    class Desk:
        env = {
            ENV + "CONFIG": str(config),
            ENV + "USER": OWNER,
            ENV + "PASSWORD": PASSWORD,
            ENV + "IMAP_HOST": "127.0.0.1",
            ENV + "IMAP_PORT": str(port),
            ENV + "AUTHSERV": SERVER,
            ENV + "RESULT_PLACE": "above",
            ENV + "LOG": str(tmp_path / "log" / "reads.jsonl"),
            "SSL_CERT_FILE": str(certificate[0]),
        }

        def run(self, *args, agent="agent-1"):
            from scitex_notification._cli._main import cli

            command = ["client-mail", *args, "--agent", agent]
            return CliRunner().invoke(cli, command, env=self.env)

        def numbers(self) -> list[str]:
            output = self.run("list", "case-1").output
            return re.findall(r"^(\d{8}) \|", output, re.M)

        def read(self, index=0, verb="read"):
            return self.run(verb, "case-1", self.numbers()[index])

        def edit(self, old: str, new: str) -> None:
            config.write_text(config.read_text().replace(old, new))

    desk = Desk()
    desk.state, desk.config, desk.tmp = state, config, tmp_path
    desk.log = tmp_path / "log" / "reads.jsonl"
    return desk


# EOF
