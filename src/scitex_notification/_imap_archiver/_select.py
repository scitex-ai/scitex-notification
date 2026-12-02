#!/usr/bin/env python3
"""Which messages may move: parse FETCH metadata, then a pure eligibility plan."""

from __future__ import annotations

import datetime as dt
import email
import email.message
import email.policy
import hashlib
import re
from dataclasses import dataclass, field
from typing import Callable, Iterable

SEEN = "\\Seen"
DELETED = "\\Deleted"
FETCH_ITEMS = (
    "(UID FLAGS INTERNALDATE "
    "BODY.PEEK[HEADER.FIELDS (MESSAGE-ID FROM TO CC DATE SUBJECT)])"
)


@dataclass(frozen=True)
class ArchiveCandidate:
    """One message's metadata, as fetched with BODY.PEEK."""

    uid: int
    flags: frozenset[str]
    internaldate: dt.datetime | None
    header: email.message.Message = field(compare=False, repr=False)

    @property
    def message_id(self) -> str:
        return str(self.header.get("Message-ID", "")).strip()

    @property
    def message_id_sha256(self) -> str:
        value = self.message_id
        return hashlib.sha256(value.encode()).hexdigest() if value else ""

    def has_flag(self, flag: str) -> bool:
        return flag.lower() in {f.lower() for f in self.flags}


def _skip_reason(item, cursor_uid, before_uid, before_date, include, require_seen):
    if item.uid > cursor_uid:
        return "unreported"
    if before_uid is not None and item.uid >= before_uid:
        return "not-before-bound"
    if before_date is not None and (
        item.internaldate is None or item.internaldate >= before_date
    ):
        return "not-before-bound"
    if include is not None and not include(item.header):
        return "not-a-reported-kind"
    if require_seen and not item.has_flag(SEEN):
        return "unread"
    if item.has_flag(DELETED):
        return "already-deleted"
    return None


def plan_archive(
    candidates: Iterable[ArchiveCandidate],
    *,
    cursor_uid: int,
    before_uid: int | None = None,
    before_date: dt.datetime | None = None,
    include: Callable[[email.message.Message], bool] | None = None,
    require_seen: bool = True,
) -> tuple[list[ArchiveCandidate], dict[str, list[int]]]:
    """Split candidates into (eligible, skipped UIDs by reason). Pure.

    Eligible = reported (``uid <= cursor_uid``), before the explicit bound
    (``uid < before_uid`` and/or INTERNALDATE before ``before_date``),
    accepted by ``include``, read (``\\Seen``; skipped when ``require_seen`` is
    False, for readers whose cursor is the record of what was read) and not
    already ``\\Deleted``.
    Each skipped UID is recorded under its first failing reason.
    """
    eligible: list[ArchiveCandidate] = []
    skipped: dict[str, list[int]] = {}
    for item in sorted(candidates, key=lambda c: c.uid):
        reason = _skip_reason(
            item, cursor_uid, before_uid, before_date, include, require_seen
        )
        if reason is None:
            eligible.append(item)
        else:
            skipped.setdefault(reason, []).append(item.uid)
    return eligible, skipped


_FETCH_UID = re.compile(rb"\bUID (\d+)")
_FETCH_FLAGS = re.compile(rb"FLAGS \(([^)]*)\)")
_FETCH_DATE = re.compile(rb'INTERNALDATE "([^"]+)"')


def _internaldate(raw: bytes | None) -> dt.datetime | None:
    if not raw:
        return None
    try:
        return dt.datetime.strptime(raw.decode().strip(), "%d-%b-%Y %H:%M:%S %z")
    except ValueError:
        return None


def parse_fetch_metadata(data) -> list[ArchiveCandidate]:
    """imaplib ``UID FETCH <set> FETCH_ITEMS`` response -> candidates."""
    found = []
    for item in data or []:
        if not isinstance(item, tuple) or len(item) < 2:
            continue
        head, header_bytes = item[0], item[1]
        uid_match = _FETCH_UID.search(head)
        if not uid_match:
            continue
        flags_match = _FETCH_FLAGS.search(head)
        date_match = _FETCH_DATE.search(head)
        found.append(
            ArchiveCandidate(
                uid=int(uid_match.group(1)),
                flags=(
                    frozenset(flags_match.group(1).decode().split())
                    if flags_match
                    else frozenset()
                ),
                internaldate=_internaldate(date_match.group(1) if date_match else None),
                header=email.message_from_bytes(
                    header_bytes or b"", policy=email.policy.default
                ),
            )
        )
    return found


# EOF
