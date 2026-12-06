#!/usr/bin/env python3
"""Move our own notices out of the junk folder into INBOX (UID MOVE only)."""

from __future__ import annotations

import datetime as dt
import email
import email.policy
import imaplib
import re
from dataclasses import dataclass, field
from email.header import decode_header, make_header
from pathlib import Path

from .._imap_archiver._guard import is_guarded, quote_mailbox
from .._imap_archiver._move import append_archive_log, server_capabilities
from .._imap_archiver._select import ArchiveCandidate, parse_fetch_metadata
from .._imap_archiver._trash import ArchiveRefused, decode_mailbox_name
from .._imap_drafts._mailbox import _entries_with_delimiter
from .._imap_drafts._place import PROTECTED_RECIPIENTS, message_id_hash
from ._file import (
    _ADDRESS_HEADERS,
    CHUNK,
    INBOX,
    _addresses,
    _check_address,
    notice_agent,
)
from ._parent import FilingRefused

# As filing's FETCH_ITEMS, plus the receiving server's authentication verdict.
RESCUE_FETCH_ITEMS = (
    "(UID FLAGS INTERNALDATE BODY.PEEK[HEADER.FIELDS "
    "(MESSAGE-ID FROM SENDER REPLY-TO TO CC BCC SUBJECT AUTHENTICATION-RESULTS"
    " RECEIVED)])"
)
_VERDICT = re.compile(r"\b(spf|dkim|dmarc)\s*=\s*([a-z]+)", re.IGNORECASE)
_AUTH_PASS = re.compile(r"^auth\s*=\s*pass(?:\s|$)", re.IGNORECASE)
_SMTP_AUTH = re.compile(r'(?<![\w.])smtp\.auth\s*=\s*(?:"([^"\r\n]+)"|([^\s;]+))', re.I)
_FAIL = re.compile(r"^\w[\w-]*(?:/\d+)?\s*=\s*fail(?:\s|$)", re.I)
_TRACE = re.compile(
    r"^(?:from\s+\S+\s+)?by\s+([A-Za-z0-9.-]+)\s+with\s+(?:ESMTPA|ESMTPSA)\b", re.I
)
_COMMENT = re.compile(r"\([^()]*\)")
_DKIM_DOMAIN = re.compile(r"\bheader\.(?:d|i)\s*=\s*(?:[^\s;@]*@)?([^\s;]+)", re.I)
_DMARC_DOMAIN = re.compile(r"\bheader\.from\s*=\s*(?:[^\s;@]*@)?([^\s;]+)", re.I)
# Folders that can never be a junk folder, whatever a launcher pins.
RESERVED_FOLDERS = frozenset({"inbox", "sent", "drafts", "trash", "archive"})
_PATH_SEPARATORS = re.compile(r"[/.\\]+")
MAX_RESCUE = 200
MAX_WHY = 3
SUBJECT_LIMIT = 200
# Header lines a mail filter adds; only these values are shown by ``why``.
_FILTER_HEADER = re.compile(
    r"^(x-.*(spam|junk|virus|filter|score|scan).*|authentication-results"
    r"|arc-authentication-results|received-spf|dkim-signature)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class JunkMessage:
    """One message of the junk folder: envelope facts only, never a body."""

    uid: int
    date: str
    sender: str
    subject: str
    unread: bool
    ours: bool
    auth: str = "none"
    verified: bool = False
    message_id_sha256: str = ""

    def as_dict(self) -> dict:
        return {
            "uid": self.uid,
            "date": self.date,
            "from": self.sender,
            "subject": self.subject,
            "unread": self.unread,
            "ours": self.ours,
            "auth": self.auth,
            "verified": self.verified,
        }


@dataclass
class RescuePlan:
    """What a rescue run found in junk, would move, and (when applied) moved."""

    folder: str = ""
    uidvalidity: str = ""
    found: int = 0
    protected: int = 0
    ours: list[JunkMessage] = field(default_factory=list)  # authenticated: these move
    unverified: list[JunkMessage] = field(default_factory=list)  # our From, not proven
    others: list[JunkMessage] = field(default_factory=list)  # filled for a full listing
    other_count: int = 0
    to_move: list[int] = field(default_factory=list)
    moved: list[int] = field(default_factory=list)
    seen: frozenset[str] = frozenset()  # Message-ID hashes of our notices in junk
    why: list[dict] = field(default_factory=list)
    applied: bool = False
    error: str | None = None
    log_path: str | None = None

    def as_dict(self) -> dict:
        return {
            "folder": self.folder,
            "applied": self.applied,
            "found": self.found,
            "ours": [item.as_dict() for item in self.ours],
            "unverified": [item.as_dict() for item in self.unverified],
            "others": [item.as_dict() for item in self.others],
            "other_count": self.other_count,
            "skipped_protected_address": self.protected,
            "to_move": len(self.to_move),
            "moved": len(self.moved),
            "why": self.why,
            "error": self.error,
        }


def _normalised(name: str) -> list[str]:
    """Path components of ``name``: case folded, whitespace and delimiters dropped."""
    parts = _PATH_SEPARATORS.split(" ".join((name or "").split()).casefold())
    return [part.strip() for part in parts if part.strip()]


def is_reserved_folder(name: str, reserved: tuple[str, ...] = ()) -> bool:
    """True when ``name`` is, or lies under, a folder a rescue must never read.

    Judged ignoring letter case, surrounding and repeated whitespace and the
    hierarchy delimiters ``/``, ``.`` and ``\\``: INBOX, Sent, Drafts, Trash,
    Archive and every name in ``reserved`` (the filing parent). A name whose
    first component is one of them, or any of whose components is one of
    ``reserved``, counts too. An empty name is reserved.
    """
    parts = _normalised(name)
    extra = {part for item in reserved for part in _normalised(item)[-1:]}
    if not parts:
        return True
    return parts[0] in RESERVED_FOLDERS | extra or bool(set(parts) & extra)


def find_junk_folder(list_lines, junk_name: str, reserved: tuple[str, ...] = ()) -> str:
    """Raw name of the one folder called exactly ``junk_name``.

    The whole decoded name must match, letter case included: a server may
    hold ``junk`` and ``Junk`` side by side, and a folder elsewhere in the
    tree that merely ends in the same word is not taken. Zero or several
    matches raise FilingRefused, without naming any other folder of the
    mailbox. A reserved name (:func:`is_reserved_folder`: INBOX, Sent,
    Drafts, Trash, Archive, the names in ``reserved``; judged ignoring case,
    whitespace and delimiters) is refused before the folder list is looked at.
    """
    if is_reserved_folder(junk_name, reserved):
        raise FilingRefused("no junk folder is configured, or the name is reserved")
    wanted = (junk_name or "").strip()
    found = [
        raw
        for flags, _delimiter, raw in _entries_with_delimiter(list_lines)
        if decode_mailbox_name(raw) == wanted and "\\noselect" not in flags
    ]
    if len(found) != 1:
        raise FilingRefused(
            f"expected exactly one folder named {junk_name!r}, found {len(found)}"
        )
    return found[0]


def auth_summary(header) -> str:
    """Verdicts from the receiving server's topmost Authentication-Results header.

    The same reading as the inbox reader's ``auth_summary``: ``spf=``,
    ``dkim=`` and ``dmarc=`` results of the first such header, lower-cased,
    or ``"none"`` when the server recorded nothing.
    """
    value = header.get("Authentication-Results")
    if not value:
        return "none"
    verdicts = [
        f"{m.group(1).lower()}={m.group(2).lower()}"
        for m in _VERDICT.finditer(str(value))
    ]
    return " ".join(dict.fromkeys(verdicts)) or "none"


def _aligned(found: str, domain: str) -> bool:
    found = found.strip().strip('"').rstrip(".").lower()
    return found == domain or found.endswith("." + domain)


def authserv_id(header) -> str:
    """Return the first Authentication-Results header's server identifier."""
    value = str(header.get("Authentication-Results", ""))
    server, delimiter, _ = value.partition(";")
    parts = server.split()
    return parts[0].casefold() if delimiter and parts else ""


def received_submission(header, authserv: str) -> bool:
    """Require an authenticated SMTP hop recorded by the pinned server."""
    value = str(header.get("Received", ""))
    while (without_comments := _COMMENT.sub(" ", value)) != value:
        value = without_comments
    trace = value.partition(";")[0].strip()
    match = _TRACE.match(trace)
    return bool(match and match[1].casefold() == authserv.casefold())


def sender_verified(header, sender: str, authserv: str) -> bool:
    """Require a pinned verifier and an aligned domain or authenticated sender."""
    if authserv_id(header) != authserv.casefold():
        return False
    value = str(header.get("Authentication-Results", ""))
    clauses = [" ".join(clause.split()) for clause in value.split(";")[1:]]
    if any(_FAIL.match(clause) for clause in clauses):
        return False
    if received_submission(header, authserv):
        for clause in clauses:
            if _AUTH_PASS.match(clause):
                accounts = _SMTP_AUTH.findall(_COMMENT.sub(" ", clause))
                if len(accounts) == 1:
                    quoted, bare = accounts[0]
                    if (quoted or bare).casefold() == sender.casefold():
                        return True
    domain = sender.rsplit("@", 1)[-1].lower()
    for clause in clauses:
        for method, pattern in (("dkim", _DKIM_DOMAIN), ("dmarc", _DMARC_DOMAIN)):
            if not re.search(rf"\b{method}\s*=\s*pass\b", clause, re.I):
                continue
            if any(_aligned(d, domain) for d in pattern.findall(clause)):
                return True
    return False


def _text(value) -> str:
    try:
        text = str(make_header(decode_header(str(value or ""))))
    except (ValueError, LookupError):
        text = str(value or "")
    return " ".join(text.split())[:SUBJECT_LIMIT]


def _describe(
    item: ArchiveCandidate, ours: bool, verified: bool = False
) -> JunkMessage:
    date = item.internaldate.isoformat() if item.internaldate else ""
    return JunkMessage(
        uid=item.uid,
        date=date,
        sender=_text(item.header.get("From", "")),
        subject=_text(item.header.get("Subject", "")),
        unread=not item.has_flag("\\Seen"),
        ours=ours,
        auth=auth_summary(item.header),
        verified=verified,
        message_id_sha256=item.message_id_sha256,
    )


def _is_ours(item: ArchiveCandidate, sender: str, owner: str) -> bool:
    """Single From is the notice sender and To/Cc names the mailbox owner."""
    if notice_agent(item.header, sender) is None:
        return False
    return owner.lower() in _addresses(item.header, "To", "Cc")


def _examine(
    client, plan: RescuePlan, sender: str, owner: str, list_all: bool, authserv: str
) -> None:
    value = (client.response("UIDVALIDITY")[1] or [b""])[-1]
    plan.uidvalidity = value.decode() if isinstance(value, bytes) else str(value)
    status, data = client.uid("SEARCH", None, "UNDELETED", "UID", "1:*")
    if status != "OK":
        raise FilingRefused("UID SEARCH failed")
    uids = sorted(int(x) for x in (data[0] or b"").split())
    for start in range(0, len(uids), CHUNK):
        chunk = ",".join(map(str, uids[start : start + CHUNK]))
        status, data = client.uid("FETCH", chunk, RESCUE_FETCH_ITEMS)
        if status != "OK":
            raise FilingRefused("UID FETCH failed")
        for item in parse_fetch_metadata(data):
            plan.found += 1
            if _addresses(item.header, *_ADDRESS_HEADERS) & PROTECTED_RECIPIENTS:
                plan.protected += 1  # counted; never listed, never moved
            elif _is_ours(item, sender, owner):
                # The gate: our From and his To are not enough; the receiving
                # pinned server must have authenticated the sender.
                if sender_verified(item.header, sender, authserv):
                    plan.ours.append(_describe(item, True, True))
                else:
                    plan.unverified.append(_describe(item, True, False))
            else:
                plan.other_count += 1
                if list_all:
                    plan.others.append(_describe(item, False))
    plan.seen = frozenset(m.message_id_sha256 for m in plan.ours if m.message_id_sha256)
    plan.to_move = [m.uid for m in plan.ours][:MAX_RESCUE]


def _why(client, plan: RescuePlan, authserv: str) -> None:
    """Filter-added header lines of our newest notices in junk (BODY.PEEK[HEADER])."""
    for message in (plan.ours + plan.unverified)[-MAX_WHY:]:
        status, data = client.uid("FETCH", str(message.uid), "(BODY.PEEK[HEADER])")
        if status != "OK":
            raise FilingRefused("UID FETCH failed")
        raw = next((x[1] for x in data or [] if isinstance(x, tuple)), b"")
        header = email.message_from_bytes(raw or b"", policy=email.policy.compat32)
        plan.why.append(
            {
                "uid": message.uid,
                "authserv_id": authserv_id(header),
                "received": received_submission(header, authserv),
                "filter_headers": [
                    {"name": name, "value": " ".join(str(value).split())[:500]}
                    for name, value in header.items()
                    if _FILTER_HEADER.match(name)
                ],
                "header_names": sorted({name.lower() for name in header.keys()}),
            }
        )


def _records(plan: RescuePlan, uids, status: str) -> list[dict]:
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    return [
        {
            "at": now,
            "action": "rescue-notice",
            "status": status,
            "mailbox": plan.folder,
            "uidvalidity": plan.uidvalidity,
            "uid": uid,
            "folder": INBOX,
        }
        for uid in uids
    ]


def _move(client, plan: RescuePlan, log_path: Path) -> None:
    append_archive_log(log_path, _records(plan, plan.to_move, "moving"))
    try:
        for start in range(0, len(plan.to_move), CHUNK):
            uids = plan.to_move[start : start + CHUNK]
            client.approve_move(uids, INBOX)
            status, _ = client.uid(
                "MOVE", ",".join(map(str, uids)), quote_mailbox(INBOX)
            )
            if status != "OK":
                raise FilingRefused("UID MOVE from the junk folder to INBOX failed")
            plan.moved.extend(uids)
    finally:
        rest = [uid for uid in plan.to_move if uid not in set(plan.moved)]
        append_archive_log(
            log_path,
            _records(plan, plan.moved, "moved") + _records(plan, rest, "not-moved"),
        )


def rescue_notices(
    client,
    *,
    junk: str,
    sender: str,
    owner: str,
    authserv: str,
    apply: bool = False,
    list_all: bool = False,
    why: bool = False,
    log_path: Path | None = None,
    reserved: tuple[str, ...] = (),
) -> RescuePlan:
    """Plan (and with ``apply=True`` perform) moving our notices from junk to INBOX.

    The mail server files some agent notices as spam on arrival. ``client``
    must be the guarded client; ``junk`` names the one junk folder (see
    :func:`find_junk_folder`). That folder is opened (EXAMINE for a dry
    run, SELECT to apply) and its messages' flags and address, Message-ID
    and Subject header fields are fetched with BODY.PEEK; no body is read.

    Only our own, authenticated notices move: the single From address is
    ``sender``, To/Cc names ``owner``, the topmost Authentication-Results
    carries the authserv-id ``authserv`` (the receiving server's name; a run
    without it is refused) and vouches for the sender
    (:func:`sender_verified`), no address header names a protected address
    (the approval keeper) and the message is not ``\\Deleted``. A message
    with our From that is not authenticated is listed in ``unverified`` and
    never moved: it is either forged or a fault in how we send, and moving
    it would hide either. The authenticated ones go to INBOX
    with ``UID MOVE``, which keeps the flags, at most ``MAX_RESCUE`` per
    run. Everything else stays in junk whatever the options: it is counted,
    and with ``list_all`` its date, From and Subject are listed. A message
    naming a protected address is counted only, never listed.

    ``why`` also fetches the header block (``BODY.PEEK[HEADER]``) of at most
    ``MAX_WHY`` of the messages with our From and reports the lines a mail filter adds
    (``X-*spam*``, ``Authentication-Results``, ...) and the other header
    names, to find why they were filed as spam.

    Authentication rests on the topmost Authentication-Results header, which
    the receiving server writes; where a server adds none, nothing is
    rescued. The guard refuses COPY, STORE, EXPUNGE, APPEND and any other
    destination; no folder is created or removed; a server without MOVE is
    refused. End the session with LOGOUT, never CLOSE.
    """
    if not is_guarded(client):
        raise FilingRefused("rescuing needs the guarded IMAP client")
    if apply and log_path is None:
        raise FilingRefused("an applied rescue needs a log path")
    sender, owner = _check_address(sender, "sender"), _check_address(owner, "owner")
    authserv = authserv.strip()
    if not re.fullmatch(r"[A-Za-z0-9.-]{1,255}", authserv):
        raise FilingRefused("no authentication server name (authserv-id) is pinned")
    try:
        capabilities = server_capabilities(client)
    except ArchiveRefused as exc:
        raise FilingRefused(str(exc)) from None
    if apply and "MOVE" not in capabilities:
        raise FilingRefused("the server does not offer MOVE; nothing is moved")
    status, lines = client.list()
    if status != "OK":
        raise FilingRefused("the server did not answer LIST")
    raw = find_junk_folder(lines, junk, reserved)
    plan = RescuePlan(folder=decode_mailbox_name(raw), applied=apply)
    if apply:
        plan.log_path = str(log_path)
        append_archive_log(Path(log_path), [])  # fail before any change
        client.approve_move((), INBOX)  # a write session: SELECT, no UID yet
    try:
        if client.select(quote_mailbox(raw), readonly=not apply)[0] != "OK":
            raise FilingRefused("the junk folder could not be opened")
        _examine(client, plan, sender, owner, list_all, authserv)
        if why:
            _why(client, plan, authserv)
        if apply and plan.to_move:
            _move(client, plan, Path(log_path))
    except (FilingRefused, imaplib.IMAP4.error, OSError) as exc:
        plan.error = f"{type(exc).__name__}: {exc}"
    finally:
        client.revoke_move()
    return plan


def describe_rescue(plan: RescuePlan) -> list[str]:
    """Human-readable lines: date, From and Subject of the listed messages."""
    verb = "moved" if plan.applied else "would move (dry run)"
    count = len(plan.moved) if plan.applied else len(plan.to_move)
    lines = [
        f"junk folder: {plan.folder} -> {INBOX}",
        f"found: {plan.found} | ours: {len(plan.ours)} "
        f"| ours-unauthenticated: {len(plan.unverified)} | others: {plan.other_count} "
        f"| protected address: {plan.protected} | {verb}: {count}",
    ]
    for item in plan.ours + plan.unverified + plan.others:
        mark = "other"
        if item.ours:
            mark = "ours " if item.verified else "UNAUTHENTICATED (not moved)"
        lines.append(
            f"  {mark} | {item.date[:16]} | {item.sender} | {item.subject} "
            f"| auth: {item.auth}"
        )
    for entry in plan.why:
        lines.append(f"  why uid {entry['uid']}:")
        for line in entry["filter_headers"]:
            lines.append(f"    {line['name']}: {line['value']}")
    if plan.error:
        lines.append(f"error: {plan.error} (unmoved mail stays in the junk folder)")
    return lines


def rescue_wanted(plan: RescuePlan, message_id: str | None) -> bool:
    """True when no Message-ID is awaited or that notice was in junk this run."""
    return not message_id or message_id_hash(message_id) in plan.seen


# EOF
