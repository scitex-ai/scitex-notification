#!/usr/bin/env python3
"""Move drafts from the Drafts folder (or its Send Later child) to Trash.

Nothing is deleted for good: the message goes to the server's Trash folder
and stays there. The source is only ever the Drafts folder or its Send
Later subfolder, the destination only ever Trash, and the guard refuses
every other folder, UID and command.
"""

from __future__ import annotations

import datetime as dt
import email
import email.policy
import hashlib
import re
from dataclasses import dataclass
from email.utils import getaddresses
from pathlib import Path

from .._imap_archiver._guard import quote_mailbox
from .._imap_archiver._move import (
    append_archive_log,
    move_method,
    move_to_trash,
    server_capabilities,
)
from .._imap_archiver._trash import (
    ArchiveRefused,
    decode_mailbox_name,
    find_trash_mailbox,
)
from ._mailbox import DraftRefused
from ._message import DRAFT_ID_HEADER
from ._place import (
    PROTECTED_RECIPIENTS,
    SEND_LATER_FOLDER,
    _check_log,
    _examine,
    _require_guard,
    _search_header,
    drafts_tree,
    message_id_hash,
)
from ._send_later import send_later_schedule

MAX_UIDS = 50
# Any of these naming a protected address keeps the draft where it is.
PARTY_HEADERS = ("From", "Sender", "Reply-To", "To", "Cc", "Bcc")
_FETCH_UID = re.compile(rb"\bUID (\d+)")
_FETCH_FLAGS = re.compile(rb"FLAGS \(([^)]*)\)")
_FETCH_DATE = re.compile(rb'INTERNALDATE "([^"]+)"')
_FETCH_SIZE = re.compile(rb"RFC822\.SIZE (\d+)")
_INSPECT_ITEMS = "(UID FLAGS INTERNALDATE RFC822.SIZE BODY.PEEK[HEADER])"
# A Message-ID that can be put in a quoted SEARCH string as it is.
_SEARCHABLE_ID = re.compile(r"<[\x21\x23-\x5b\x5d-\x7e]+>")


@dataclass(frozen=True)
class Target:
    """The folders of one run, resolved from the server's LIST response."""

    source: str  # display name: "Drafts" or "Drafts/Send Later"
    source_raw: str
    trash: str
    trash_raw: str
    trash_how: str
    method: str


@dataclass(frozen=True)
class DraftItem:
    """One inspected draft: what the dry run shows and what the move checks."""

    uid: int
    sender: str
    to: str
    cc: str
    subject: str
    date: str
    draft_id: str
    send_later: dict | None
    message_id: str
    header_sha256: str
    flags: tuple[str, ...]
    internaldate: str
    size: int

    def as_dict(self) -> dict:
        return {
            "uid": self.uid,
            "from": self.sender,
            "to": self.to,
            "cc": self.cc,
            "subject": self.subject,
            "date": self.date,
            "draft_id": self.draft_id,
            "send_later": self.send_later,
            **self.identity(),
        }

    def identity(self) -> dict:
        """How the draft is recognised: its Message-ID, else its header."""
        if self.message_id:
            return {"message_id_sha256": message_id_hash(self.message_id)}
        return {"message_id_sha256": "", "header_sha256": self.header_sha256}


def resolve_target(client, mailbox: str, send_later_folder: str) -> Target:
    """LIST and CAPABILITY -> the source folder, the Trash folder, the method.

    Refused: a ``mailbox`` that is not the Drafts folder or its Send Later
    child, no unique Trash folder, a Trash folder inside the drafts tree,
    and a server with neither MOVE nor UIDPLUS (a plain EXPUNGE could remove
    other ``\\Deleted`` mail for good).
    """
    status, lines = client.list()
    if status != "OK":
        raise DraftRefused("the server did not answer LIST")
    tree = drafts_tree(lines, send_later_folder)
    if mailbox not in tree:
        raise DraftRefused(
            f"{mailbox!r} is not a drafts folder; only: {', '.join(sorted(tree))}"
        )
    try:
        trash_raw, how = find_trash_mailbox(lines)
        method = move_method(server_capabilities(client))
    except ArchiveRefused as exc:
        raise DraftRefused(str(exc)) from None
    if trash_raw in tree.values():
        raise DraftRefused("the Trash folder is a drafts folder; nothing is moved")
    if method == "unsupported":
        raise DraftRefused(
            "the server offers neither MOVE nor UIDPLUS; a plain EXPUNGE could "
            "permanently remove other \\Deleted mail, so nothing is moved"
        )
    return Target(
        source=mailbox,
        source_raw=tree[mailbox],
        trash=decode_mailbox_name(trash_raw),
        trash_raw=trash_raw,
        trash_how=how,
        method=method,
    )


def fetch_one(client, uid: int, items: str) -> tuple[bytes, bytes] | None:
    """``(metadata, literal)`` of one UID FETCH; ``None`` when the UID is absent.

    The metadata a server writes after the literal is joined to what it
    wrote before it, so FLAGS and INTERNALDATE are found in either place.
    """
    status, data = client.uid("FETCH", str(int(uid)), items)
    if status != "OK":
        raise DraftRefused("the server refused FETCH")
    data = list(data or [])
    for index, item in enumerate(data):
        if not isinstance(item, tuple) or len(item) < 2:
            continue
        tail = data[index + 1] if index + 1 < len(data) else b""
        meta = item[0] + b" " + (tail if isinstance(tail, bytes) else b"")
        match = _FETCH_UID.search(meta)
        if match and int(match.group(1)) == int(uid):
            return meta, item[1]
    return None


def fetch_flags(meta: bytes) -> tuple[str, ...]:
    """The flags of a FETCH response, without ``\\Recent`` (it cannot be set)."""
    match = _FETCH_FLAGS.search(meta)
    flags = match.group(1).decode("ascii", "replace").split() if match else []
    return tuple(sorted(f for f in flags if f.lower() != "\\recent"))


def fetch_internaldate(meta: bytes) -> str:
    match = _FETCH_DATE.search(meta)
    return match.group(1).decode("ascii", "replace") if match else ""


def fetch_size(meta: bytes) -> int | None:
    match = _FETCH_SIZE.search(meta)
    return int(match.group(1)) if match else None


def raw_values(message, header: str) -> list[str]:
    """The values of ``header`` as written, without the policy's parsing."""
    wanted = header.lower()
    return [str(v) for name, v in message.raw_items() if name.lower() == wanted]


def header_text(message, header: str) -> str:
    """``header`` decoded for display; as written when it cannot be parsed.

    The header parser raises ValueError on an address whose encoded name
    holds a line break; such a draft is still shown and can still be moved.
    """
    try:
        return str(message.get(header, ""))
    except ValueError:
        return " ".join(" ".join(raw_values(message, header)).split())


def refuse_protected_party(message) -> None:
    """Raise DraftRefused when any party header names a protected address."""
    fields = []
    for header in PARTY_HEADERS:
        fields += raw_values(message, header)
    named = {address.strip().lower() for _name, address in getaddresses(fields)}
    if named & PROTECTED_RECIPIENTS:
        raise DraftRefused(
            "this draft names a protected address; it is not shown or changed"
        )


def inspect_draft(
    client, uid: int, mailbox: str, *, need_message_id: bool = True
) -> DraftItem:
    """One draft of the opened folder, from ``BODY.PEEK[HEADER]`` (no flag set).

    Refused: a UID that is not there, a draft naming a protected address
    (the approval keeper) in From, Sender, Reply-To, To, Cc or Bcc, and,
    with ``need_message_id``, a draft whose Message-ID is missing or cannot
    be searched for. Without it such a draft has ``message_id`` ``""`` and is
    recognised by its header bytes and size (phone mail apps save drafts
    without a Message-ID).
    """
    found = fetch_one(client, uid, _INSPECT_ITEMS)
    if found is None:
        raise DraftRefused(f"no message with UID {int(uid)} in {mailbox!r}")
    meta, raw = found
    message = email.message_from_bytes(raw, policy=email.policy.default)
    refuse_protected_party(message)
    message_id = header_text(message, "Message-ID").strip()
    if not _SEARCHABLE_ID.fullmatch(message_id):
        if need_message_id:
            raise DraftRefused(
                f"UID {int(uid)} has no usable Message-ID; a move could not be verified"
            )
        message_id = ""
    return DraftItem(
        uid=int(uid),
        sender=header_text(message, "From"),
        to=header_text(message, "To"),
        cc=header_text(message, "Cc"),
        subject=header_text(message, "Subject"),
        date=header_text(message, "Date"),
        draft_id=header_text(message, DRAFT_ID_HEADER).strip(),
        send_later=send_later_schedule(message),
        message_id=message_id,
        header_sha256=hashlib.sha256(raw).hexdigest(),
        flags=fetch_flags(meta),
        internaldate=fetch_internaldate(meta),
        size=fetch_size(meta) or 0,
    )


def search_message_id(client, message_id: str) -> set[int]:
    """UIDs of the opened folder whose Message-ID header holds ``message_id``."""
    return set(_search_header(client, "Message-ID", f'"{message_id}"'))


def _all_uids(client) -> set[int]:
    """Every UID of the opened folder."""
    status, data = client.uid("SEARCH", "ALL")
    if status != "OK":
        raise DraftRefused("the server refused UID SEARCH ALL")
    words = b" ".join(d for d in data if isinstance(d, bytes)).split()
    return {int(w) for w in words if w.isdigit()}


def _fingerprints(client, uids) -> dict[int, tuple[str, int]]:
    """``(SHA-256 of the header, size)`` of each of ``uids`` still there."""
    found = {}
    for uid in sorted(uids):
        fetched = fetch_one(client, uid, _INSPECT_ITEMS)
        if fetched is not None:
            meta, raw = fetched
            found[uid] = (hashlib.sha256(raw).hexdigest(), fetch_size(meta) or 0)
    return found


def _uid_present(client, uid: int) -> bool:
    status, data = client.uid("SEARCH", "UID", str(int(uid)))
    if status != "OK":
        raise DraftRefused("the server refused UID SEARCH")
    words = b" ".join(d for d in data if isinstance(d, bytes)).split()
    return str(int(uid)).encode() in words


def _records(target: Target, uidvalidity, items, status: str, action: str) -> list:
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    return [
        {
            "at": now,
            "action": action,
            "status": status,
            "mailbox": target.source,
            "uidvalidity": uidvalidity,
            "uid": item.uid,
            **item.identity(),
            "trash": target.trash,
            "method": target.method,
        }
        for item in items
    ]


def move_verified(
    client,
    target: Target,
    items: list[DraftItem],
    uidvalidity: int | None,
    log_path: Path,
    action: str = "trash-draft",
) -> list[dict]:
    """Move the inspected ``items`` to Trash, then check where they are.

    The folder is opened with SELECT and each message is read again first:
    a changed UIDVALIDITY or header refuses the whole move (DraftRefused)
    before anything is written. The guard allows SELECT of this one source
    folder and ``UID MOVE`` (or, without MOVE, ``UID COPY`` + ``UID STORE
    +FLAGS.SILENT (\\Deleted)`` + ``UID EXPUNGE`` of these UIDs) into Trash,
    and is closed again whatever happens. Afterwards both folders are
    examined: each result says whether the UID is gone from the source and
    which new UIDs carry its Message-ID in Trash. A draft without one is
    looked for among the UIDs that are new in Trash, by header bytes and
    size. Nothing in Trash is ever flagged or expunged.
    """
    _examine(client, target.trash_raw)
    before = {
        i.message_id: search_message_id(client, i.message_id)
        for i in items
        if i.message_id
    }
    without_id = any(not i.message_id for i in items)
    trash_before = _all_uids(client) if without_id else set()
    uids = [item.uid for item in items]
    client.approve_draft_trash(uids, target.source_raw, target.trash_raw)
    try:
        status, _ = client.select(quote_mailbox(target.source_raw))
        if status != "OK":
            raise DraftRefused(f"cannot open {target.source!r} for the move")
        _, values = client.response("UIDVALIDITY")
        if (int(values[0]) if values and values[0] else None) != uidvalidity:
            raise DraftRefused("UIDVALIDITY changed; nothing is moved")
        for item in items:
            again = inspect_draft(
                client, item.uid, target.source, need_message_id=False
            )
            if (again.message_id, again.header_sha256) != (
                item.message_id,
                item.header_sha256,
            ):
                raise DraftRefused(
                    f"UID {item.uid} changed since it was inspected; nothing is moved"
                )
        append_archive_log(
            log_path, _records(target, uidvalidity, items, "moving", action)
        )
        try:
            move_to_trash(client, uids, target.trash_raw, target.method)
        except ArchiveRefused as exc:
            raise DraftRefused(str(exc)) from None
    finally:
        client.revoke_archive()
    _examine(client, target.source_raw)
    left = {item.uid for item in items if _uid_present(client, item.uid)}
    _examine(client, target.trash_raw)
    new = _fingerprints(client, _all_uids(client) - trash_before) if without_id else {}
    results = []
    for item in items:
        if item.message_id:
            arrived = sorted(
                search_message_id(client, item.message_id) - before[item.message_id]
            )
            same_id = sum(1 for i in items if i.message_id == item.message_id)
        else:
            mark = (item.header_sha256, item.size)
            arrived = [uid for uid, seen in new.items() if seen == mark]
            same_id = sum(1 for i in items if (i.header_sha256, i.size) == mark)
        results.append(
            {
                **item.as_dict(),
                "absent_from_source": item.uid not in left,
                "trash_uids": arrived,
                "verified": item.uid not in left and len(arrived) >= same_id,
            }
        )
    done = [i for i, r in zip(items, results) if r["verified"]]
    rest = [i for i, r in zip(items, results) if not r["verified"]]
    append_archive_log(
        log_path,
        _records(target, uidvalidity, done, "moved", action)
        + _records(target, uidvalidity, rest, "unverified", action),
    )
    return results


def _check_uids(uids) -> list[int]:
    try:
        checked = sorted({int(uid) for uid in uids})
    except (TypeError, ValueError):
        raise DraftRefused("a UID must be a number") from None
    if not checked or checked[0] < 1:
        raise DraftRefused("name at least one UID, each 1 or more")
    if len(checked) > MAX_UIDS:
        raise DraftRefused(f"at most {MAX_UIDS} UIDs in one run")
    return checked


def trash_drafts(
    client,
    mailbox: str,
    uids,
    *,
    apply: bool = False,
    log_path=None,
    send_later_folder: str = SEND_LATER_FOLDER,
    uidvalidity: int | None = None,
) -> dict:
    """Plan (and with ``apply=True`` perform) moving drafts to Trash.

    ``mailbox`` must be the Drafts folder or its Send Later subfolder, as
    :func:`scan_drafts` names them; ``uids`` are UIDs of that folder. The
    destination is the folder the server marks ``\\Trash`` (else one unique
    well-known name). Every named message is inspected first
    (``BODY.PEEK[HEADER]``); one that is missing, or names a protected
    address, refuses the whole run (DraftRefused) before any change.
    ``uidvalidity`` pins the UIDVALIDITY a previous dry run reported: a
    different value is refused, so a UID cannot mean another message.

    Returns mailbox, trash, method, uidvalidity, ``applied`` and
    ``messages`` (uid, from, to, cc, subject, date, draft_id, send_later;
    after a move also ``absent_from_source``, ``trash_uids`` and
    ``verified``), plus ``verified`` for the run. A message is moved, never
    removed: nothing is expunged from Trash, and a server without MOVE or
    UIDPLUS is refused. ``apply`` needs ``log_path`` (0600 JSON lines: UID
    and SHA-256 of the Message-ID, or of the header of a draft without one;
    no address or subject).
    """
    _require_guard(client)
    uids = _check_uids(uids)
    if apply:
        if log_path is None:
            raise DraftRefused("an applied move needs a log path")
        log_path = _check_log(log_path)
    target = resolve_target(client, mailbox, send_later_folder)
    found = _examine(client, target.source_raw)
    if uidvalidity is not None and found != int(uidvalidity):
        raise DraftRefused(
            f"UIDVALIDITY of {mailbox!r} is {found}, not {uidvalidity}; "
            "the UIDs may name other messages"
        )
    items = [inspect_draft(client, uid, mailbox, need_message_id=False) for uid in uids]
    result = {
        "mailbox": target.source,
        "trash": target.trash,
        "trash_how": target.trash_how,
        "method": target.method,
        "uidvalidity": found,
        "applied": apply,
        "messages": [item.as_dict() for item in items],
    }
    if apply:
        result["messages"] = move_verified(client, target, items, found, log_path)
        result["verified"] = all(m["verified"] for m in result["messages"])
    return result


# EOF
