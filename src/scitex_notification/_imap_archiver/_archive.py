#!/usr/bin/env python3
"""Plan, and on request apply, the archive of reported and read messages."""

from __future__ import annotations

import datetime as dt
import email.message
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ._guard import is_guarded
from ._move import (
    append_archive_log,
    log_records,
    move_method,
    move_to_trash,
    server_capabilities,
)
from ._select import FETCH_ITEMS, ArchiveCandidate, parse_fetch_metadata, plan_archive
from ._trash import ArchiveRefused, decode_mailbox_name, find_trash_mailbox

CHUNK = 200


@dataclass
class ArchivePlan:
    """What an archive run found, would move, and (when applied) moved."""

    mailbox: str
    uidvalidity: str
    trash: str
    trash_found_by: str
    method: str
    bound_uid: int
    eligible: list[ArchiveCandidate] = field(default_factory=list)
    skipped: dict[str, list[int]] = field(default_factory=dict)
    applied: bool = False
    moved: list[int] = field(default_factory=list)
    log_path: str | None = None

    @property
    def trash_display(self) -> str:
        return decode_mailbox_name(self.trash)


def _open(client, mailbox: str, apply: bool, uidvalidity: str) -> str:
    if client.select(mailbox, readonly=not apply)[0] != "OK":
        raise ArchiveRefused(f"{mailbox} could not be opened")
    value = (client.response("UIDVALIDITY")[1] or [b""])[-1]
    value = value.decode() if isinstance(value, bytes) else str(value)
    if not uidvalidity or value != str(uidvalidity):
        raise ArchiveRefused(
            "UIDVALIDITY changed since the cursor was written; run the reader "
            "first so the cursor names the current messages"
        )
    return value


def _candidates(client, bound: int) -> list[ArchiveCandidate]:
    if bound < 1:
        return []
    status, data = client.uid("SEARCH", None, "UID", f"1:{bound}")
    if status != "OK":
        raise ArchiveRefused("UID SEARCH failed")
    # "1:N" also matches the highest UID when every UID exceeds N; re-check.
    uids = sorted(u for u in (int(x) for x in (data[0] or b"").split()) if u <= bound)
    found: list[ArchiveCandidate] = []
    for start in range(0, len(uids), CHUNK):
        chunk = ",".join(map(str, uids[start : start + CHUNK]))
        status, data = client.uid("FETCH", chunk, FETCH_ITEMS)
        if status != "OK":
            raise ArchiveRefused("UID FETCH failed")
        found.extend(parse_fetch_metadata(data))
    return found


def _apply(client, plan: ArchivePlan, log_path: Path) -> None:
    by_uid = {item.uid: item for item in plan.eligible}
    plan.applied = True
    plan.log_path = str(log_path)
    client.approve_archive(by_uid, plan.trash)
    append_archive_log(log_path, log_records(plan, plan.eligible, "moving"))
    try:
        plan.moved = move_to_trash(client, sorted(by_uid), plan.trash, plan.method)
    finally:
        done = set(plan.moved)
        append_archive_log(
            log_path,
            log_records(plan, [by_uid[u] for u in sorted(done)], "moved")
            + log_records(
                plan,
                [by_uid[u] for u in sorted(by_uid) if u not in done],
                "not-moved",
            ),
        )


def archive_processed(
    client,
    *,
    cursor_uid: int,
    uidvalidity: str,
    before_uid: int | None = None,
    before_date: dt.datetime | None = None,
    include: Callable[[email.message.Message], bool] | None = None,
    apply: bool = False,
    log_path: Path | None = None,
    mailbox: str = "INBOX",
    require_seen: bool = True,
) -> ArchivePlan:
    """Plan (and with ``apply=True`` perform) the archive on a logged-in client.

    ``client`` must be a :class:`GuardedIMAP4_SSL` (or :class:`GuardedIMAP4`).
    ``cursor_uid``/``uidvalidity`` come from the reader's cursor; when the
    server's UIDVALIDITY differs the cursor no longer names the same
    messages, so the run is refused. At least one of ``before_uid`` /
    ``before_date`` is required. A dry run opens the mailbox with EXAMINE
    and changes nothing; an applied run needs ``log_path``. With
    ``require_seen=False`` the cursor alone records what was read (a reader
    that fetches with BODY.PEEK never sets ``\\Seen``); the explicit bound
    still applies. Close the
    session with LOGOUT, never CLOSE (the guard refuses CLOSE).
    """
    if not is_guarded(client):
        raise ArchiveRefused("archive needs a GuardedIMAP4_SSL client")
    if before_uid is None and before_date is None:
        raise ArchiveRefused("an explicit before bound (UID or date) is required")
    if apply and log_path is None:
        raise ArchiveRefused("an applied archive needs a log path")
    method = move_method(server_capabilities(client))
    status, lines = client.list()
    if status != "OK":
        raise ArchiveRefused("LIST failed")
    trash, found_by = find_trash_mailbox(lines)
    if trash.casefold() == mailbox.casefold():
        raise ArchiveRefused("the Trash folder is the mailbox being archived")
    if apply and method == "unsupported":
        move_to_trash(client, [], trash, method)  # raises ArchiveRefused
    if apply:  # a write session: SELECT is allowed, no UID is approved yet
        client.approve_archive((), trash)
    try:
        validity = _open(client, mailbox, apply, uidvalidity)
        bound = cursor_uid if before_uid is None else min(cursor_uid, before_uid - 1)
        plan = ArchivePlan(mailbox, validity, trash, found_by, method, bound)
        plan.eligible, plan.skipped = plan_archive(
            _candidates(client, bound),
            cursor_uid=cursor_uid,
            before_uid=before_uid,
            before_date=before_date,
            include=include,
            require_seen=require_seen,
        )
        if apply and plan.eligible:
            _apply(client, plan, log_path)
    finally:
        client.revoke_archive()
    return plan


_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f​-‏‪-‮⁦-⁩]")


def _clean(value) -> str:
    return " ".join(_CONTROL.sub(" ", str(value)).split())[:120]


def describe_plan(plan: ArchivePlan, limit: int = 200) -> list[str]:
    """Human-readable lines; header values are stripped of control characters."""
    count = len(plan.moved) if plan.applied else len(plan.eligible)
    lines = [
        f"mailbox: {plan.mailbox} (UIDVALIDITY {plan.uidvalidity}) | trash: "
        f"{plan.trash_display} (found by {plan.trash_found_by}) | method: {plan.method}",
        f"bound: UID <= {plan.bound_uid} | "
        f"{'moved' if plan.applied else 'would move (dry run)'}: {count}",
    ]
    for reason, uids in sorted(plan.skipped.items()):
        lines.append(f"skipped ({reason}): {len(uids)}")
    for item in plan.eligible[:limit]:
        when = (
            item.internaldate.strftime("%Y-%m-%d %H:%M %z")
            if item.internaldate
            else "?"
        )
        lines.append(
            f"  uid {item.uid} | {when} | {_clean(item.header.get('Subject', ''))} "
            f"| msgid sha256:{item.message_id_sha256[:12] or '-'}"
        )
    if len(plan.eligible) > limit:
        lines.append(f"  ... {len(plan.eligible) - limit} more")
    return lines


# EOF
