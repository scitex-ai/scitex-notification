#!/usr/bin/env python3
"""Find the mails of one case in every folder; read-only (EXAMINE, BODY.PEEK).

Of mail that does not match nothing leaves this module, not even a count, with
two exceptions. A mail from a listed sender whose subject has the case's number
with another number behind it is returned as its date and UID
(:attr:`Scan.left_out`). A mail from an exact address of the case that the own
server vouches for, but that names neither the case nor a mail of it, is
returned as its date alone (:attr:`Scan.more`).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import imaplib
import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from .._imap_archiver._guard import is_guarded, quote_mailbox
from .._imap_archiver._trash import decode_mailbox_name, list_entries
from ._auth import AuthResult, MailServer, read_auth
from ._headers import (
    Fields,
    answered_ids,
    clean,
    message_id_of,
    names_a_longer_number,
    names_a_word,
    read_fields,
    single_sender,
    subject_of,
)
from ._settings import ClientCase

CHUNK = 100
MAX_MESSAGE_BYTES = 40 * 1024 * 1024
HEADER_NAMES = (
    "from",
    "to",
    "cc",
    "subject",
    "date",
    "message-id",
    "in-reply-to",
    "references",
    "authentication-results",
    "received",
)
_ITEMS = (
    "(UID INTERNALDATE RFC822.SIZE BODY.PEEK[HEADER.FIELDS "
    f"({' '.join(HEADER_NAMES).upper()})])"
)
_UID = re.compile(rb"\bUID (\d+)")
_SIZE = re.compile(rb"RFC822\.SIZE (\d+)")
_DATE = re.compile(rb'INTERNALDATE "([^"]+)"')
#: RFC 6154 attributes worth showing next to a folder name.
_SPECIAL = ("\\Trash", "\\Archive", "\\All", "\\Junk", "\\Sent", "\\Drafts")


class ReadRefused(Exception):
    """Nothing (more) is read; the text says why."""


@dataclass(frozen=True)
class CaseMail:
    """One mail of the case: header facts only, never a body."""

    number: str
    folder: str
    folder_label: str
    uid: int
    uidvalidity: str
    size: int
    date: dt.datetime
    sender: str
    subject: str
    auth: AuthResult
    message_id: str
    fields: Fields = field(repr=False)

    @property
    def message_id_sha256(self) -> str:
        return hashlib.sha256(self.message_id.encode()).hexdigest()


@dataclass
class Scan:
    mails: list[CaseMail] = field(default_factory=list)
    more: list[dt.date] = field(default_factory=list)
    left_out: list[tuple[dt.date, int]] = field(default_factory=list)
    unopened: int = 0


def _fetch(client, uids, items: str) -> Iterator[tuple[bytes, bytes]]:
    """(server's own part, message bytes) per message of a UID FETCH."""
    status, data = client.uid("FETCH", ",".join(map(str, uids)), items)
    if status != "OK":
        raise ReadRefused("UID FETCH failed")
    data = list(data or [])
    for item, after in zip(data, [*data[1:], None]):
        if isinstance(item, tuple):
            tail = after if isinstance(after, bytes) else b""
            yield item[0] + b" " + tail, item[1]


def _number(match: re.Match | None) -> int:
    return int(match[1]) if match else 0


def _folders(client, scan: Scan) -> list[tuple[str, str]]:
    """(raw name, label) of every folder that can be opened, Trash and Archive too.

    A line of the server that names a folder in a way nobody can read counts as
    a folder that was not opened.
    """
    status, lines = client.list()
    if status != "OK":
        raise ReadRefused("the server did not answer LIST")
    found = {}
    for line in lines or []:
        # What is left of a line after a literal is no line of its own.
        if (isinstance(line, tuple) or (line or b"").strip()) and not list_entries(
            [line]
        ):
            scan.unopened += 1
    for flags, raw in list_entries(lines):
        lower = {flag.lower() for flag in flags}
        if lower & {"\\noselect", "\\nonexistent"}:
            continue
        use = [name[1:] for name in _SPECIAL if name.lower() in lower]
        label = clean(decode_mailbox_name(raw), single_line=True)
        found[raw] = label + (f" ({', '.join(use)})" if use else "")
    return list(found.items())


def _open(client, folder: str) -> str | None:
    """EXAMINE; the folder's UIDVALIDITY, or None when it cannot be opened."""
    try:
        if client.select(quote_mailbox(folder), readonly=True)[0] != "OK":
            return None
    except (PermissionError, UnicodeError, imaplib.IMAP4.error) as exc:
        if isinstance(exc, imaplib.IMAP4.abort):
            raise
        return None
    value = (client.response("UIDVALIDITY")[1] or [b""])[-1] or b""
    return value.decode("ascii", "replace")


def _mail_number(fields: Fields, size: int, verified: bool) -> str:
    """Eight digits made from the mail itself.

    They stay the same when other mail arrives and when this one is moved or
    copied. A forgery of a genuine mail gets another number: ``verified``
    differs.
    """
    text = repr((_comparable(fields), size, verified)).encode()
    return f"{int(hashlib.sha256(text).hexdigest()[:16], 16) % 10**8:08d}"


def _comparable(fields: Fields) -> list[tuple[str, str]]:
    return [(name, " ".join(value.split())) for name, value in fields]


def _candidates(client, case: ClientCase, authserv: MailServer, scan: Scan):
    """Mails since the case's first day whose single sender is a listed one."""
    since = f"{case.since.day}-{_MONTHS[case.since.month - 1]}-{case.since.year}"
    seen = set()
    for folder, label in _folders(client, scan):
        uidvalidity = _open(client, folder)
        if uidvalidity is None:
            scan.unopened += 1
            continue
        uids: set[int] = set()
        for domain in case.search_domains:
            status, data = client.uid("SEARCH", "SINCE", since, "FROM", f'"{domain}"')
            if status != "OK":
                raise ReadRefused("UID SEARCH failed")
            uids |= {int(x) for line in data or [] for x in (line or b"").split()}
        ordered = sorted(uids)
        for start in range(0, len(ordered), CHUNK):
            for meta, raw in _fetch(client, ordered[start : start + CHUNK], _ITEMS):
                uid, size = _number(_UID.search(meta)), _number(_SIZE.search(meta))
                mail = _judge(case, authserv, raw, meta, size)
                if uid not in uids or mail is None or mail["number"] in seen:
                    continue
                seen.add(mail["number"])
                yield CaseMail(
                    folder=folder,
                    folder_label=label,
                    uid=uid,
                    uidvalidity=uidvalidity,
                    size=size,
                    **mail,
                )


_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def _judge(
    case: ClientCase, authserv: MailServer, raw: bytes, meta: bytes, size: int
):
    """Header facts of a mail from a listed sender, or None (nothing is kept)."""
    fields = read_fields(raw or b"", HEADER_NAMES)
    sender = single_sender(fields)
    if sender is None or not case.allows_sender(sender):
        return None
    stamp = _DATE.search(meta)
    try:
        date = dt.datetime.strptime(stamp[1].decode().strip(), "%d-%b-%Y %H:%M:%S %z")
    except (TypeError, ValueError):
        return None
    if date.date() < case.since:
        return None
    auth = read_auth(fields, sender, authserv, case.mailbox)
    return {
        "number": _mail_number(fields, size, auth.verified),
        "date": date,
        "sender": sender,
        "subject": subject_of(fields),
        "auth": auth,
        "message_id": message_id_of(fields),
        "fields": fields,
    }


def scan_case(client, case: ClientCase, authserv: MailServer) -> Scan:
    """Every mail of ``case``, oldest first.

    A mail belongs to the case when its sender is listed and

    * a subject word of the case stands in its subject, or
    * it answers (In-Reply-To, References) a mail of the case, its sender is
      one of the case's exact addresses and the server ``authserv`` vouches
      for it. Only a vouched-for mail can start or carry on such a thread, so
      nobody can pull a mail in by forging one that names it.
    """
    if not is_guarded(client):
        raise ReadRefused("reading needs the guarded IMAP client")
    scan = Scan()
    waiting, longer = [], []
    for mail in _candidates(client, case, authserv, scan):
        if names_a_word(mail.subject, case.words):
            scan.mails.append(mail)
            continue
        if names_a_longer_number(mail.subject, case.words):
            longer.append(mail)
        if mail.sender in case.addresses and mail.auth.verified:
            waiting.append(mail)
    known = {m.message_id for m in scan.mails if m.auth.verified and m.message_id}
    while joined := [m for m in waiting if answered_ids(m.fields) & known]:
        scan.mails.extend(joined)
        known |= {m.message_id for m in joined if m.message_id}
        waiting = [m for m in waiting if m not in joined]
    scan.mails.sort(key=lambda m: (m.date, m.number))
    scan.left_out = sorted(
        (m.date.date(), m.uid) for m in longer if m not in scan.mails
    )
    scan.more = sorted(m.date.date() for m in waiting if m not in longer)
    return scan


def pick(scan: Scan, number: str) -> CaseMail:
    """The mail of that number; any other number gets one and the same answer."""
    found = [mail for mail in scan.mails if mail.number == number]
    if len(found) != 1:
        raise ReadRefused("this case has no mail with that number; run list again")
    return found[0]


def fetch_message(client, mail: CaseMail) -> bytes:
    """The whole message, refused unless it still is the mail that was judged."""
    if mail.size > MAX_MESSAGE_BYTES:
        raise ReadRefused(f"the mail is larger than {MAX_MESSAGE_BYTES} bytes")
    if _open(client, mail.folder) != mail.uidvalidity:
        raise ReadRefused("the folder changed meanwhile; run list again")
    for meta, raw in _fetch(client, [mail.uid], "(UID BODY.PEEK[])"):
        if _number(_UID.search(meta)) != mail.uid:
            continue
        if _comparable(read_fields(raw, HEADER_NAMES)) != _comparable(mail.fields):
            raise ReadRefused("the mail is not the one that was checked")
        return raw
    raise ReadRefused("the mail was moved meanwhile; run list again")


# EOF
