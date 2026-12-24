#!/usr/bin/env python3
"""Move approved UIDs into Trash (MOVE, or UIDPLUS COPY/\\Deleted/UID EXPUNGE) and log them."""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
from typing import Iterable

from ._guard import quote_mailbox
from ._trash import ArchiveRefused

CHUNK = 200


def server_capabilities(client) -> frozenset[str]:
    status, data = client.capability()
    if status != "OK" or not data:
        raise ArchiveRefused("the server did not answer CAPABILITY")
    words = b" ".join(d for d in data if isinstance(d, bytes)).decode().upper()
    return frozenset(words.split())


def move_method(capabilities: Iterable[str]) -> str:
    """'move' (RFC 6851), 'copy-delete-uid-expunge' (RFC 4315) or 'unsupported'."""
    caps = {c.upper() for c in capabilities}
    if "MOVE" in caps:
        return "move"
    if "UIDPLUS" in caps:
        return "copy-delete-uid-expunge"
    return "unsupported"


def _chunks(uids: list[int], size: int = CHUNK):
    for start in range(0, len(uids), size):
        yield uids[start : start + size]


def _move_chunk(client, uid_set: str, target: str, method: str, moved: int) -> None:
    if method == "move":
        if client.uid("MOVE", uid_set, target)[0] != "OK":
            raise ArchiveRefused(f"UID MOVE failed after {moved} moved")
        return
    if client.uid("COPY", uid_set, target)[0] != "OK":  # nothing flagged yet
        raise ArchiveRefused(f"UID COPY failed after {moved} moved")
    if client.uid("STORE", uid_set, "+FLAGS.SILENT", "(\\Deleted)")[0] != "OK":
        raise ArchiveRefused("UID STORE \\Deleted failed; the copies are in Trash")
    if client.uid("EXPUNGE", uid_set)[0] != "OK":
        raise ArchiveRefused("UID EXPUNGE failed; the copies are in Trash")


def move_to_trash(client, uids: list[int], trash: str, method: str) -> list[int]:
    """Move ``uids`` into ``trash`` and return the UIDs moved.

    Raises ArchiveRefused on a server without MOVE or UIDPLUS (a plain
    EXPUNGE could permanently remove other ``\\Deleted`` mail) and on the
    first failed command. The client's guard must already approve these
    UIDs and this Trash folder.
    """
    if method == "unsupported":
        raise ArchiveRefused(
            "the server offers neither MOVE nor UIDPLUS; a plain EXPUNGE could "
            "permanently remove other \\Deleted mail, so nothing is moved"
        )
    moved: list[int] = []
    target = quote_mailbox(trash)
    for chunk in _chunks(sorted(uids)):
        _move_chunk(client, ",".join(str(u) for u in chunk), target, method, len(moved))
        moved.extend(chunk)
    return moved


def append_archive_log(path: Path, records: Iterable[dict]) -> None:
    """Append JSON lines to a 0600 file in a 0700 directory; symlinks refused."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.parent.is_symlink() or path.is_symlink():
        raise ArchiveRefused(f"refusing symlinked archive log {path}")
    os.chmod(path.parent, 0o700)
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as stream:
        for record in records:
            stream.write(json.dumps(record, sort_keys=True) + "\n")
    os.chmod(path, 0o600)


def log_records(plan, items, status: str) -> list[dict]:
    """One record per message: UID, UIDVALIDITY, Message-ID hash; no address or subject."""
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    return [
        {
            "at": now,
            "status": status,
            "mailbox": plan.mailbox,
            "uidvalidity": plan.uidvalidity,
            "uid": item.uid,
            "message_id_sha256": item.message_id_sha256,
            "trash": plan.trash_display,
            "method": plan.method,
        }
        for item in items
    ]


# EOF
