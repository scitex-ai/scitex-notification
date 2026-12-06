#!/usr/bin/env python3
"""Move filed mail back from the parent's subfolders into INBOX (UID MOVE only)."""

from __future__ import annotations

import datetime as dt
import imaplib
from dataclasses import dataclass, field
from pathlib import Path

from .._imap_archiver._guard import is_guarded, quote_mailbox
from .._imap_archiver._move import append_archive_log, server_capabilities
from .._imap_archiver._select import parse_fetch_metadata
from .._imap_archiver._trash import ArchiveRefused
from .._imap_drafts._place import PROTECTED_RECIPIENTS
from ._file import (
    _ADDRESS_HEADERS,
    CHUNK,
    FETCH_ITEMS,
    INBOX,
    _addresses,
    _list_folders,
)
from ._parent import FilingRefused


@dataclass
class RestoredFolder:
    """One subfolder of the parent: what is in it, what moves, what moved."""

    folder: str  # relative to the filing parent
    uidvalidity: str = ""
    found: int = 0
    unread: int = 0
    to_move: list[int] = field(default_factory=list)
    protected: list[int] = field(default_factory=list)
    moved: list[int] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "folder": self.folder,
            "found": self.found,
            "unread": self.unread,
            "to_move": len(self.to_move),
            "skipped_protected_address": len(self.protected),
            "moved": len(self.moved),
        }


@dataclass
class RestorePlan:
    """What a restore run found, would move, and (when applied) moved."""

    parent: str = ""
    folders: list[RestoredFolder] = field(default_factory=list)
    applied: bool = False
    error: str | None = None
    log_path: str | None = None

    def as_dict(self) -> dict:
        return {
            "parent": self.parent,
            "applied": self.applied,
            "folders": [folder.as_dict() for folder in self.folders],
            "to_move": sum(len(folder.to_move) for folder in self.folders),
            "moved": sum(len(folder.moved) for folder in self.folders),
            "error": self.error,
        }


def _records(
    plan: RestorePlan, folder: RestoredFolder, uids, status: str
) -> list[dict]:
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    return [
        {
            "at": now,
            "action": "restore-notice",
            "status": status,
            "mailbox": f"{plan.parent}/{folder.folder}",
            "uidvalidity": folder.uidvalidity,
            "uid": uid,
            "folder": INBOX,
        }
        for uid in uids
    ]


def _examine(client, folder: RestoredFolder) -> None:
    """Fill ``folder`` from the selected mailbox: SEARCH and BODY.PEEK only."""
    value = (client.response("UIDVALIDITY")[1] or [b""])[-1]
    folder.uidvalidity = value.decode() if isinstance(value, bytes) else str(value)
    status, data = client.uid("SEARCH", None, "UNDELETED", "UID", "1:*")
    if status != "OK":
        raise FilingRefused("UID SEARCH failed")
    uids = sorted(int(x) for x in (data[0] or b"").split())
    for start in range(0, len(uids), CHUNK):
        chunk = ",".join(map(str, uids[start : start + CHUNK]))
        status, data = client.uid("FETCH", chunk, FETCH_ITEMS)
        if status != "OK":
            raise FilingRefused("UID FETCH failed")
        for item in parse_fetch_metadata(data):
            folder.found += 1
            folder.unread += not item.has_flag("\\Seen")
            if _addresses(item.header, *_ADDRESS_HEADERS) & PROTECTED_RECIPIENTS:
                folder.protected.append(item.uid)
            elif not item.has_flag("\\Deleted"):
                folder.to_move.append(item.uid)


def _move(client, plan: RestorePlan, folder: RestoredFolder, log_path: Path) -> None:
    append_archive_log(log_path, _records(plan, folder, folder.to_move, "moving"))
    try:
        for start in range(0, len(folder.to_move), CHUNK):
            uids = folder.to_move[start : start + CHUNK]
            client.approve_move(uids, INBOX)
            status, _ = client.uid(
                "MOVE", ",".join(map(str, uids)), quote_mailbox(INBOX)
            )
            if status != "OK":
                raise FilingRefused(f"UID MOVE from {folder.folder!r} to INBOX failed")
            folder.moved.extend(uids)
    finally:
        rest = [uid for uid in folder.to_move if uid not in set(folder.moved)]
        append_archive_log(
            log_path,
            _records(plan, folder, folder.moved, "moved")
            + _records(plan, folder, rest, "not-moved"),
        )


def restore_notices(
    client,
    *,
    parent: str,
    apply: bool = False,
    log_path: Path | None = None,
) -> RestorePlan:
    """Plan (and with ``apply=True`` perform) moving filed mail back to INBOX.

    The reverse of :func:`file_notices`, for when filing is switched off.
    ``client`` must be the guarded client. Each existing subfolder of the
    one folder named ``parent`` is opened (EXAMINE for a dry run, SELECT to
    apply) and every message in it is moved to INBOX with ``UID MOVE``,
    which keeps its flags, so read mail stays read and unread stays unread.
    The source is only ever a subfolder of the parent and the destination
    only ever INBOX. A message naming a protected address (the approval
    keeper) in any address header, or flagged ``\\Deleted``, stays where it
    is. The guard refuses COPY, STORE, EXPUNGE, APPEND and any other
    destination; no folder is created or removed; a server without MOVE is
    refused. The run stops at the first failure: what was not moved stays
    in its subfolder and is reported in ``error``. This does not read the
    filing knob. End the session with LOGOUT, never CLOSE.
    """
    if not is_guarded(client):
        raise FilingRefused("restoring needs the guarded IMAP client")
    if apply and log_path is None:
        raise FilingRefused("an applied restore needs a log path")
    try:
        capabilities = server_capabilities(client)
    except ArchiveRefused as exc:
        raise FilingRefused(str(exc)) from None
    if apply and "MOVE" not in capabilities:
        raise FilingRefused("the server does not offer MOVE; nothing is moved")
    folders = _list_folders(client, parent)
    plan = RestorePlan(parent=folders.parent_display, applied=apply)
    if apply:
        plan.log_path = str(log_path)
        append_archive_log(Path(log_path), [])  # fail before any change
        client.approve_move((), INBOX)  # a write session: SELECT, no UID yet
    try:
        for name, raw in sorted(folders.children.items()):
            folder = RestoredFolder(folder=name)
            plan.folders.append(folder)
            if apply:  # the UIDs approved in the previous subfolder mean nothing here
                client.approve_move((), INBOX)
            if client.select(quote_mailbox(raw), readonly=not apply)[0] != "OK":
                raise FilingRefused(f"subfolder {name!r} could not be opened")
            _examine(client, folder)
            if apply and folder.to_move:
                _move(client, plan, folder, Path(log_path))
    except (FilingRefused, imaplib.IMAP4.error, OSError) as exc:
        plan.error = f"{type(exc).__name__}: {exc}"
    finally:
        client.revoke_move()
    return plan


def describe_restore(plan: RestorePlan) -> list[str]:
    """Human-readable lines: folder names and counts only."""
    verb = "moved" if plan.applied else "would move (dry run)"
    lines = [f"parent: {plan.parent} -> {INBOX}"]
    for folder in plan.folders:
        count = len(folder.moved) if plan.applied else len(folder.to_move)
        lines.append(
            f"  {folder.folder}: {folder.found} found ({folder.unread} unread), "
            f"{verb}: {count}, protected address: {len(folder.protected)}"
        )
    if plan.error:
        lines.append(f"error: {plan.error} (unmoved mail stays in its subfolder)")
    return lines


# EOF
