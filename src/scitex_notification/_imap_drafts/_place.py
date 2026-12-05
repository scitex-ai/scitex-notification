#!/usr/bin/env python3
"""Place a draft in the Drafts folder (IMAP APPEND only) and list placed drafts."""

from __future__ import annotations

import datetime as dt
import email
import email.policy
import hashlib
import ipaddress
import re
import ssl
from dataclasses import asdict, dataclass
from pathlib import Path

from .._imap_archiver._guard import (
    GuardedIMAP4,
    GuardedIMAP4_SSL,
    is_guarded,
    quote_mailbox,
)
from .._imap_archiver._move import append_archive_log
from .._imap_archiver._trash import ArchiveRefused, decode_mailbox_name
from ._mailbox import DraftRefused, find_drafts_mailbox
from ._message import DRAFT_ID_HEADER, Draft, check_draft_id
from ._send_later import (
    SEND_LATER_AT_HEADER,
    SEND_LATER_RECUR_HEADER,
    send_later_schedule,
)

DRAFT_FLAGS = "(\\Draft \\Seen)"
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
    status, _ = client.select(quote_mailbox(name), readonly=True)  # EXAMINE
    if status != "OK":
        raise DraftRefused(f"cannot open {decode_mailbox_name(name)!r} read-only")
    _, values = client.response("UIDVALIDITY")
    uidvalidity = int(values[0]) if values and values[0] else None
    return name, how, uidvalidity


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


def put_draft(client, draft: Draft, *, log_path, refuse_duplicate: bool = True):
    """APPEND ``draft`` to the Drafts folder with ``\\Draft``; log and return it.

    The folder is the one the server marks ``\\Drafts`` (else one unique
    well-known name). With ``refuse_duplicate`` a draft whose
    ``X-SciTeX-Draft-Id`` is already there is refused before any write.
    The guard allows this one APPEND into that folder and nothing else:
    there is no SMTP, send, STORE, COPY, MOVE or EXPUNGE path. One JSON
    line (UID, UIDVALIDITY, SHA-256 of the Message-ID, draft id, time) is
    appended to ``log_path`` (0600).
    """
    _require_guard(client)
    log_path = _check_log(log_path)
    name, how, uidvalidity = _open_drafts(client)
    if refuse_duplicate:
        existing = _search_draft_id(client, draft.draft_id)
        if existing:
            raise DraftRefused(
                f"draft id {draft.draft_id!r} is already in Drafts (UID {existing})"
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
    append_archive_log(log_path, [{"action": "append", **placed.as_dict()}])
    return placed


def _parse_fetch(data) -> list[tuple[int, bytes]]:
    out = []
    for item in data or []:
        if isinstance(item, tuple) and len(item) >= 2:
            match = _FETCH_UID.search(item[0])
            if match:
                out.append((int(match.group(1)), item[1]))
    return out


def list_drafts(client) -> list[dict]:
    """Drafts this tool placed, and drafts scheduled with Send Later.

    A draft is listed when it carries ``X-SciTeX-Draft-Id`` (placed by this
    tool) or ``X-Send-Later-At`` (the mailbox owner scheduled it with the
    Thunderbird Send Later add-on; ``draft_id`` is ``""`` when Thunderbird
    rewrote it). Each entry has uid, draft_id, to, subject, date and
    ``send_later``: ``None``, or the schedule from
    :func:`send_later_schedule`.

    Read-only: EXAMINE, ``UID SEARCH HEADER`` and ``BODY.PEEK`` header
    fetches; flags never change.
    """
    _require_guard(client)
    name, _how, uidvalidity = _open_drafts(client)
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
                    "mailbox": decode_mailbox_name(name),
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


# EOF
