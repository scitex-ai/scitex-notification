#!/usr/bin/env python3
"""Place a draft in the Drafts folder (IMAP APPEND only) and list placed drafts."""

from __future__ import annotations

import datetime as dt
import email
import email.policy
import fcntl
import hashlib
import ipaddress
import re
import ssl
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from email.utils import getaddresses
from pathlib import Path

from .._imap_archiver._guard import (
    GuardedIMAP4,
    GuardedIMAP4_SSL,
    is_guarded,
    quote_mailbox,
)
from .._imap_archiver._move import append_archive_log
from .._imap_archiver._trash import (
    ArchiveRefused,
    decode_mailbox_name,
    list_entries,
)
from ._mailbox import (
    DraftRefused,
    find_drafts_mailbox,
    find_drafts_subfolder,
    find_same_named_mailboxes,
)
from ._message import DRAFT_ID_HEADER, Draft, check_draft_id
from ._same_mail import MailsFound, find_mails, own_moves, read_hidden, seen_code
from ._send_later import (
    SEND_LATER_AT_HEADER,
    SEND_LATER_RECUR_HEADER,
    send_later_schedule,
)

DRAFT_FLAGS = "(\\Draft \\Seen)"
# The Send Later add-on's default name for its subfolder of Drafts.
SEND_LATER_FOLDER = "Send Later"
# show_draft reads at most this much of one message.
MAX_SHOW_BYTES = 1024 * 1024
# show_draft never shows a draft addressed to one of these. A reply to the
# approval keeper carries a one-time authenticator code, and a mail client
# autosaves a half-written reply to the server: whoever could read it could
# spend the code. A constant on purpose: no option or variable changes it.
PROTECTED_RECIPIENTS = frozenset({"keeper@scitex.ai"})
# A reason shorter than this says nothing.
MIN_REASON = 12
LOCK_SECONDS = 60
_APPENDUID = re.compile(rb"\[APPENDUID (\d+) (\d+)\]", re.IGNORECASE)
_FETCH_UID = re.compile(rb"\bUID (\d+)")
_LIST_FIELDS = (
    f"(X-SCITEX-DRAFT-ID {SEND_LATER_AT_HEADER.upper()} "
    f"{SEND_LATER_RECUR_HEADER.upper()} MESSAGE-ID SUBJECT TO DATE)"
)


@dataclass(frozen=True)
class PlacedDraft:
    """What was appended: where, under which UID, and the draft's identity."""

    mailbox: str
    how: str
    uidvalidity: int | None
    uid: int | None
    draft_id: str
    message_id_sha256: str
    at: str

    def as_dict(self) -> dict:
        return asdict(self)


def message_id_hash(message_id: str) -> str:
    return hashlib.sha256(str(message_id).strip().encode()).hexdigest()


def _is_loopback(host: str) -> bool:
    if str(host).lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def connect_drafts_imap(
    host: str, port: int, user: str, password: str, tls: bool = True, timeout=30
):
    """Log in with the guarded client (implicit TLS, certificate verified).

    ``tls=False`` is allowed only for a loopback host (local test servers).
    """
    if not tls and not _is_loopback(host):
        raise DraftRefused("plain IMAP is allowed only to a loopback address")
    if tls:
        client = GuardedIMAP4_SSL(
            host, int(port), ssl_context=ssl.create_default_context(), timeout=timeout
        )
    else:
        client = GuardedIMAP4(host, int(port), timeout=timeout)
    client.login(user, password)
    return client


def _require_guard(client) -> None:
    if not is_guarded(client):
        raise DraftRefused("drafts need the guarded IMAP client")


def _open_drafts(client) -> tuple[str, str, int | None]:
    """LIST, pick the Drafts folder, EXAMINE it; return (raw name, how, UIDVALIDITY)."""
    status, lines = client.list()
    if status != "OK":
        raise DraftRefused("the server did not answer LIST")
    name, how = find_drafts_mailbox(lines)
    return name, how, _examine(client, name)


def _examine(client, name: str) -> int | None:
    """EXAMINE ``name`` (read-only) and return its UIDVALIDITY."""
    status, _ = client.select(quote_mailbox(name), readonly=True)  # EXAMINE
    if status != "OK":
        raise DraftRefused(f"cannot open {decode_mailbox_name(name)!r} read-only")
    _, values = client.response("UIDVALIDITY")
    return int(values[0]) if values and values[0] else None


def _search_draft_id(client, draft_id: str) -> list[int]:
    value = '""' if draft_id == "" else f'"{check_draft_id(draft_id)}"'
    return _search_header(client, DRAFT_ID_HEADER, value)


def _search_header(client, header: str, value: str = '""') -> list[int]:
    """UIDs whose ``header`` contains ``value`` (``""``: the header exists)."""
    status, data = client.uid("SEARCH", "HEADER", header, value)
    if status != "OK":
        raise DraftRefused("the server refused SEARCH HEADER")
    words = b" ".join(d for d in data if isinstance(d, bytes)).split()
    return sorted(int(w) for w in words if w.isdigit())


def _check_log(log_path: Path) -> Path:
    """Fail before APPEND when the log cannot be written (0600, no symlinks)."""
    try:
        append_archive_log(Path(log_path), [])
    except (ArchiveRefused, OSError) as exc:
        raise DraftRefused(f"cannot write the draft log: {exc}") from None
    return Path(log_path)


def _check_recipients(
    client, draft: Draft, log_path, owner, hidden_path, why_needed, seen, owner_word
) -> dict:
    """Refuse a mail these recipients have, or may have; return what is logged.

    Raises :class:`MailsFound` unless ``seen`` is the code of exactly the
    list that is there now and, for the same mail, ``owner_word`` names the
    mail (``uid N``) in which the mailbox owner asked for it; for any other
    mail of the last 90 days a sentence in ``why_needed`` is enough.
    """
    why_needed, owner_word = (
        " ".join(str(v or "").split()) for v in (why_needed, owner_word)
    )
    if owner_word and not re.search(r"\buid \d+", owner_word, re.I):
        raise DraftRefused("the owner's word needs the mail it stands in: 'uid N: ...'")
    found = find_mails(
        client,
        draft.raw,
        examine=_examine,
        search_header=_search_header,
        send_later_folder=SEND_LATER_FOLDER,
        owner=owner,
        moves=own_moves(log_path),
        hidden=read_hidden(hidden_path) if hidden_path else None,
    )
    record = {"mails_found": [f"{f.mailbox} UID {f.uid}" for f in found]}
    if owner_word and (not found or seen == seen_code(found)):
        return {**record, "owner_word": owner_word}
    if any(f.why for f in found):
        raise MailsFound(found)
    if found and (len(why_needed) < MIN_REASON or seen != seen_code(found)):
        raise MailsFound(found)
    return {**record, "why_needed": why_needed} if found else record


@contextmanager
def _one_at_a_time(log_path: Path, seconds: float):
    """Hold a lock of this host, so that two agents cannot place one mail twice."""
    with open(log_path.with_name("put.lock"), "a", encoding="utf-8") as handle:
        end = time.monotonic() + seconds
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > end:
                    raise DraftRefused(
                        "another draft is being placed; try again in a minute"
                    ) from None
                time.sleep(0.2)
        yield


def put_draft(
    client, draft: Draft, *, log_path, lock_seconds: float = LOCK_SECONDS, **options
):
    """APPEND ``draft`` to the Drafts folder with ``\\Draft``; log and return it.

    The folder is the one the server marks ``\\Drafts`` (else one unique
    well-known name). With ``refuse_duplicate`` a draft whose
    ``X-SciTeX-Draft-Id`` is already there is refused before any write.

    Then Sent, Trash, Drafts and its Send Later subfolder are searched for
    every recipient, 90 days back (:func:`find_mails`). The same mail, or one
    the mailbox owner threw away, is refused; only ``owner_word`` ("uid N:
    ...", the owner's mail that asks for it) places it. Any other mail found
    raises :class:`MailsFound` with the list and its code; the draft is
    placed when ``why_needed`` says in a sentence why it is still needed and
    ``seen`` is that code. The owner's word needs the code too. The answers go
    to the log. A lock lets one draft at a time through on this host. ``hidden_path`` names
    the file with the domains whose text is never shown; without it no text
    is shown. A folder that cannot be read refuses the draft.
    The guard allows this one APPEND into that folder and nothing else:
    there is no SMTP, send, STORE, COPY, MOVE or EXPUNGE path. One JSON
    line (UID, UIDVALIDITY, SHA-256 of the Message-ID, draft id, time) is
    appended to ``log_path`` (0600).
    """
    _require_guard(client)
    log_path = _check_log(log_path)
    with _one_at_a_time(log_path, lock_seconds):
        return _put_draft(client, draft, log_path=log_path, **options)


def _put_draft(
    client,
    draft: Draft,
    *,
    log_path,
    refuse_duplicate: bool = True,
    why_needed: str = "",
    seen: str = "",
    owner_word: str = "",
    hidden_path=None,
):
    """See :func:`put_draft`."""
    name, how, uidvalidity = _open_drafts(client)
    if refuse_duplicate:
        existing = _search_draft_id(client, draft.draft_id)
        if existing:
            raise DraftRefused(
                f"draft id {draft.draft_id!r} is already in Drafts (UID {existing})"
            )
    owner = " ".join(
        address
        for _name, address in getaddresses(
            [str(email.message_from_bytes(draft.raw).get("From", ""))]
        )
    )
    checked = _check_recipients(
        client, draft, log_path, owner, hidden_path, why_needed, seen, owner_word
    )
    client.approve_draft_append(name)
    try:
        status, data = client.append(quote_mailbox(name), DRAFT_FLAGS, None, draft.raw)
    finally:
        client.revoke_draft_append()
    if status != "OK":
        raise DraftRefused("the server refused APPEND; nothing was placed")
    uid = None
    match = _APPENDUID.search(b" ".join(d for d in data if isinstance(d, bytes)))
    if match:
        uidvalidity, uid = int(match.group(1)), int(match.group(2))
    else:  # no UIDPLUS: find it by its draft id
        client.select(quote_mailbox(name), readonly=True)
        found = _search_draft_id(client, draft.draft_id)
        uid = found[-1] if found else None
    placed = PlacedDraft(
        mailbox=decode_mailbox_name(name),
        how=how,
        uidvalidity=uidvalidity,
        uid=uid,
        draft_id=draft.draft_id,
        message_id_sha256=message_id_hash(draft.message_id),
        at=dt.datetime.now(dt.timezone.utc).isoformat(),
    )
    record = {"action": "append", **placed.as_dict(), **checked}
    append_archive_log(log_path, [record])
    return placed


def _parse_fetch(data) -> list[tuple[int, bytes]]:
    out = []
    for item in data or []:
        if isinstance(item, tuple) and len(item) >= 2:
            match = _FETCH_UID.search(item[0])
            if match:
                out.append((int(match.group(1)), item[1]))
    return out


def scan_drafts(client, send_later_folder: str = SEND_LATER_FOLDER) -> dict:
    """List the Drafts folder and its Send Later subfolder; say what was read.

    The Send Later add-on can keep scheduled messages in a subfolder of
    Drafts (its "Store scheduled messages in subfolder" setting, default
    name ``Send Later``). That child of the Drafts folder is found in the
    LIST response, with the delimiter the server reports, and examined too.
    ``send_later_folder=""`` skips it.

    Returns ``drafts`` (see :func:`list_drafts`), ``mailboxes`` (the folders
    examined) and ``send_later_mailbox`` (the subfolder, or ``None`` when the
    server has none). For the subfolder it also returns
    ``send_later_messages`` (how many messages it holds, scheduled or not)
    and ``send_later_subscribed`` (from LSUB; a mail client hides a folder
    that is not subscribed; ``None`` when LSUB gave no answer).
    ``send_later_elsewhere`` names the other folders whose last path
    component is that name, in any case. A subfolder that exists but cannot
    be opened raises DraftRefused: it is never reported as empty.

    Read-only: LIST, LSUB, EXAMINE, ``UID SEARCH HEADER`` and ``BODY.PEEK``
    header fetches; flags never change.
    """
    _require_guard(client)
    status, lines = client.list()
    if status != "OK":
        raise DraftRefused("the server did not answer LIST")
    name, _how = find_drafts_mailbox(lines)
    child, elsewhere, subscribed, messages = None, [], None, None
    if send_later_folder:
        child = find_drafts_subfolder(lines, name, send_later_folder)
        elsewhere = [
            decode_mailbox_name(n)
            for n in find_same_named_mailboxes(lines, send_later_folder)
            if n != child
        ]
    if child is not None:
        status, subscriptions = client.lsub()
        if status == "OK":
            subscribed = child in {n for _flags, n in list_entries(subscriptions)}
    drafts, mailboxes = [], []
    for raw_name in (name, child):
        if raw_name is None:
            continue
        client.response("EXISTS")  # drop the count of the folder read before
        uidvalidity = _examine(client, raw_name)
        if raw_name == child:
            _, counts = client.response("EXISTS")
            messages = int(counts[-1]) if counts and counts[-1] else None
        drafts += _listed(client, decode_mailbox_name(raw_name), uidvalidity)
        mailboxes.append(decode_mailbox_name(raw_name))
    return {
        "drafts": drafts,
        "mailboxes": mailboxes,
        "send_later_mailbox": decode_mailbox_name(child) if child else None,
        "send_later_messages": messages,
        "send_later_subscribed": subscribed,
        "send_later_elsewhere": elsewhere,
    }


def list_drafts(client, send_later_folder: str = SEND_LATER_FOLDER) -> list[dict]:
    """Drafts this tool placed, and drafts scheduled with Send Later.

    A draft is listed when it carries ``X-SciTeX-Draft-Id`` (placed by this
    tool) or ``X-Send-Later-At`` (the mailbox owner scheduled it with the
    Thunderbird Send Later add-on; ``draft_id`` is ``""`` when Thunderbird
    rewrote it). Each entry has mailbox, uid, draft_id, to, subject, date and
    ``send_later``: ``None``, or the schedule from
    :func:`send_later_schedule`. The Drafts folder and its Send Later
    subfolder are read (:func:`scan_drafts`); a UID is unique within its
    ``mailbox`` only.
    """
    return scan_drafts(client, send_later_folder)["drafts"]


def _listed(client, mailbox: str, uidvalidity: int | None) -> list[dict]:
    """The listed drafts of the examined folder, by UID."""
    uids = sorted(
        set(_search_draft_id(client, ""))
        | set(_search_header(client, SEND_LATER_AT_HEADER))
    )
    drafts = []
    for start in range(0, len(uids), 200):
        chunk = ",".join(str(u) for u in uids[start : start + 200])
        status, data = client.uid(
            "FETCH", chunk, f"(UID BODY.PEEK[HEADER.FIELDS {_LIST_FIELDS}])"
        )
        if status != "OK":
            raise DraftRefused("the server refused FETCH")
        for uid, raw in _parse_fetch(data):
            headers = email.message_from_bytes(raw, policy=email.policy.default)
            draft_id = str(headers.get(DRAFT_ID_HEADER, "")).strip()
            send_later = send_later_schedule(headers)
            if not draft_id and send_later is None:
                continue
            drafts.append(
                {
                    "mailbox": mailbox,
                    "uidvalidity": uidvalidity,
                    "uid": uid,
                    "draft_id": draft_id,
                    "send_later": send_later,
                    "to": str(headers.get("To", "")),
                    "subject": str(headers.get("Subject", "")),
                    "date": str(headers.get("Date", "")),
                    "message_id_sha256": message_id_hash(headers.get("Message-ID", "")),
                }
            )
    return sorted(drafts, key=lambda d: d["uid"])


def _refuse_protected(message) -> None:
    """Raise DraftRefused when To, Cc or Bcc names a protected recipient.

    Nothing of the draft is returned: no header, no text.
    """
    fields = []
    for header in ("To", "Cc", "Bcc"):
        fields += [str(value) for value in message.get_all(header, [])]
    addressed = {address.strip().lower() for _name, address in getaddresses(fields)}
    if addressed & PROTECTED_RECIPIENTS:
        raise DraftRefused(
            "this draft is addressed to a protected recipient; not shown"
        )


def drafts_tree(list_lines, send_later_folder: str = SEND_LATER_FOLDER) -> dict:
    """``{display name: raw name}`` of the Drafts folder and its Send Later child.

    These two folders are the only ones the drafts verbs open. The child is
    left out when the server has none or ``send_later_folder`` is ``""``.
    """
    name, _how = find_drafts_mailbox(list_lines)
    allowed = [name]
    if send_later_folder:
        allowed.append(find_drafts_subfolder(list_lines, name, send_later_folder))
    return {decode_mailbox_name(n): n for n in allowed if n is not None}


def _text_of(part) -> str:
    """The text of a body part with LF line ends; "" when there is none."""
    if part is None:
        return ""
    return str(part.get_content()).replace("\r\n", "\n")


def show_draft(
    client,
    mailbox: str,
    uid: int,
    send_later_folder: str = SEND_LATER_FOLDER,
    max_bytes: int = MAX_SHOW_BYTES,
) -> dict:
    """One draft's headers and text body, so its wording can be checked.

    Only the Drafts folder and its Send Later subfolder can be read:
    ``mailbox`` must be one of the names :func:`scan_drafts` reports, any
    other folder raises DraftRefused. Returns mailbox, uid, size,
    ``truncated`` (the message is longer than ``max_bytes``), the From, To,
    Cc, Subject and Date headers, ``draft_id``, ``send_later``, ``text``
    (the plain-text part, else the HTML part as written) and
    ``attachments`` (file name and type only; nothing is decoded or saved).

    A draft whose To, Cc or Bcc names one of ``PROTECTED_RECIPIENTS`` is
    refused whole (DraftRefused), before any header or text is returned.

    Read-only: LIST, EXAMINE and one ``UID FETCH`` with ``BODY.PEEK[]``;
    ``\\Seen`` and every other flag stay as they are.
    """
    _require_guard(client)
    status, lines = client.list()
    if status != "OK":
        raise DraftRefused("the server did not answer LIST")
    readable = drafts_tree(lines, send_later_folder)
    if mailbox not in readable:
        raise DraftRefused(
            f"{mailbox!r} is not readable here; only: {', '.join(sorted(readable))}"
        )
    _examine(client, readable[mailbox])
    status, data = client.uid(
        "FETCH", str(int(uid)), f"(UID RFC822.SIZE BODY.PEEK[]<0.{int(max_bytes)}>)"
    )
    if status != "OK":
        raise DraftRefused("the server refused FETCH")
    found = [item for item in data or [] if isinstance(item, tuple) and len(item) >= 2]
    if not found:
        raise DraftRefused(f"no message with UID {int(uid)} in {mailbox!r}")
    envelope, raw = found[0][0], found[0][1]
    size = re.search(rb"RFC822\.SIZE (\d+)", envelope)
    size = int(size.group(1)) if size else len(raw)
    message = email.message_from_bytes(raw, policy=email.policy.default)
    _refuse_protected(message)
    body = message.get_body(preferencelist=("plain", "html"))
    return {
        "mailbox": mailbox,
        "uid": int(uid),
        "size": size,
        "truncated": size > len(raw),
        "from": str(message.get("From", "")),
        "to": str(message.get("To", "")),
        "cc": str(message.get("Cc", "")),
        "subject": str(message.get("Subject", "")),
        "date": str(message.get("Date", "")),
        "draft_id": str(message.get(DRAFT_ID_HEADER, "")).strip(),
        "send_later": send_later_schedule(message),
        "text": _text_of(body),
        "attachments": [
            {"filename": part.get_filename() or "", "type": part.get_content_type()}
            for part in message.iter_attachments()
        ],
    }


# EOF
