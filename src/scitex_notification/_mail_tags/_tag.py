#!/usr/bin/env python3
"""Add or remove one keyword on every mail of one folder, and read it back."""

from __future__ import annotations

import datetime as dt
import imaplib
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from .._imap_archiver._guard import KEYWORD, is_guarded, quote_mailbox
from .._imap_archiver._move import append_archive_log
from .._imap_archiver._select import parse_fetch_metadata
from .._notice_filing._file import (
    _ADDRESS_HEADERS,
    FETCH_ITEMS,
    PROTECTED_RECIPIENTS,
    _addresses,
)

CHUNK = 100


class TagRefused(Exception):
    """Nothing (more) is tagged; the text says why."""


@dataclass
class TagPlan:
    folder: str
    keyword: str
    remove: bool = False
    applied: bool = False
    found: int = 0
    uidvalidity: str = ""
    to_change: list[int] = field(default_factory=list)
    changed: list[int] = field(default_factory=list)
    protected: list[int] = field(default_factory=list)
    error: str = ""

    def as_dict(self) -> dict:
        return {
            "folder": self.folder,
            "keyword": self.keyword,
            "remove": self.remove,
            "applied": self.applied,
            "found": self.found,
            "to_change": len(self.to_change),
            "changed": len(self.changed),
            "protected": len(self.protected),
            "error": self.error,
        }


def _metadata(client, uids: list[int] | None = None) -> list:
    if uids is None:
        status, data = client.uid("SEARCH", None, "UNDELETED", "UID", "1:*")
        if status != "OK":
            raise TagRefused("UID SEARCH failed")
        uids = sorted(int(x) for x in (data[0] or b"").split())
    items = []
    for start in range(0, len(uids), CHUNK):
        chunk = ",".join(map(str, uids[start : start + CHUNK]))
        status, data = client.uid("FETCH", chunk, FETCH_ITEMS)
        if status != "OK":
            raise TagRefused("UID FETCH failed")
        items += parse_fetch_metadata(data)
    return items


def _response(client, name: str) -> str:
    value = (client.response(name)[1] or [b""])[-1] or b""
    return value.decode("ascii", "replace") if isinstance(value, bytes) else str(value)


def _check_server_keeps(client, keyword: str) -> None:
    """A server that drops the keyword at the end of the session is refused."""
    kept = _response(client, "PERMANENTFLAGS").strip("()").split()
    if "\\*" not in kept and keyword.lower() not in (word.lower() for word in kept):
        raise TagRefused("the server does not keep new keywords in this folder")


def _records(plan: TagPlan, uids, status: str) -> list[dict]:
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    action = "remove-tag" if plan.remove else "add-tag"
    return [
        {
            "at": now,
            "action": action,
            "status": status,
            "mailbox": plan.folder,
            "uidvalidity": plan.uidvalidity,
            "uid": uid,
            "keyword": plan.keyword,
        }
        for uid in uids
    ]


def _store(client, plan: TagPlan, log_path: Path) -> None:
    append_archive_log(log_path, _records(plan, plan.to_change, "tagging"))
    client.approve_keywords(plan.to_change, plan.folder, [plan.keyword])
    sign = "-" if plan.remove else "+"
    for start in range(0, len(plan.to_change), CHUNK):
        chunk = ",".join(map(str, plan.to_change[start : start + CHUNK]))
        status, _ = client.uid(
            "STORE", chunk, f"{sign}FLAGS.SILENT", f"({plan.keyword})"
        )
        if status != "OK":
            raise TagRefused("UID STORE failed")


def tag_folder(
    client,
    *,
    folder: str,
    keyword: str,
    remove: bool = False,
    apply: bool = False,
    uids: Iterable[int] | None = None,
    uidvalidity: str = "",
    limit: int | None = None,
    log_path: Path | None = None,
) -> TagPlan:
    """Plan (with ``apply=True``: perform) one keyword on the mail of ``folder``.

    ``client`` must be the guarded client and ``folder`` the mailbox name as the
    server spells it. Mail that already is as wanted, that is flagged
    ``\\Deleted`` or names a protected address stays untouched. ``uids`` names
    the mails meant (default: all); with the ``uidvalidity`` they were listed under,
    a folder that was renumbered since is refused. ``limit``
    changes only the first N (a trial). What counts as changed is what a second
    read of the flags shows, not what the server answered. Undo: the same call
    with ``remove`` reversed, for the UIDs of the log.
    """
    if not is_guarded(client):
        raise TagRefused("tagging needs the guarded IMAP client")
    if not KEYWORD.fullmatch(keyword):
        raise TagRefused(f"not a keyword of ours: {keyword!r}")
    if apply and log_path is None:
        raise TagRefused("an applied run needs a log path")
    wanted = None if uids is None else {int(uid) for uid in uids}
    plan = TagPlan(folder=folder, keyword=keyword, remove=remove, applied=apply)
    try:
        if apply:
            append_archive_log(Path(log_path), [])  # fail before any change
            client.approve_keywords((), folder, [keyword])
        if client.select(quote_mailbox(folder), readonly=not apply)[0] != "OK":
            raise TagRefused(f"folder {folder!r} could not be opened")
        plan.uidvalidity = _response(client, "UIDVALIDITY")
        if uidvalidity and uidvalidity != plan.uidvalidity:
            raise TagRefused("the folder was renumbered since the mails were listed")
        if apply and not remove:
            _check_server_keeps(client, keyword)
        for item in _metadata(client):
            if wanted is not None and item.uid not in wanted:
                continue
            plan.found += 1
            if _addresses(item.header, *_ADDRESS_HEADERS) & PROTECTED_RECIPIENTS:
                plan.protected.append(item.uid)
            elif item.has_flag(keyword) == remove:
                plan.to_change.append(item.uid)
        if limit is not None:
            plan.to_change = plan.to_change[: max(0, limit)]
        if apply and plan.to_change:
            try:
                _store(client, plan, Path(log_path))
            finally:
                plan.changed = [
                    item.uid
                    for item in _metadata(client, plan.to_change)
                    if item.has_flag(keyword) != remove
                ]
                missed = sorted(set(plan.to_change) - set(plan.changed))
                append_archive_log(
                    Path(log_path),
                    _records(plan, plan.changed, "done")
                    + _records(plan, missed, "not-changed"),
                )
            if missed:
                raise TagRefused(f"{len(missed)} mails did not take the change")
    except (TagRefused, imaplib.IMAP4.error, PermissionError, OSError) as exc:
        plan.error = f"{type(exc).__name__}: {exc}"
    finally:
        client.revoke_keywords()
    return plan


def describe_tagging(plan: TagPlan) -> str:
    """One line: folder, keyword and counts; no subject and no address."""
    verb = "remove" if plan.remove else "add"
    count = len(plan.changed) if plan.applied else len(plan.to_change)
    done = "done" if plan.applied else "would change (dry run)"
    line = f"{plan.folder}: {plan.found} found, {verb} {plan.keyword}, {done}: {count}"
    if plan.protected:
        line += f", protected: {len(plan.protected)}"
    return line + (f", ERROR {plan.error}" if plan.error else "")


# EOF
