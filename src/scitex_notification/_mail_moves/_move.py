#!/usr/bin/env python3
"""UID MOVE of named mails between two existing folders, and a check of both."""

from __future__ import annotations

import datetime as dt
import imaplib
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from .._imap_archiver._guard import is_guarded, quote_mailbox
from .._imap_archiver._move import append_archive_log, server_capabilities
from .._imap_archiver._trash import ArchiveRefused
from .._mail_tags._tag import TagRefused, _metadata, _response
from .._notice_filing._file import (
    _ADDRESS_HEADERS,
    PROTECTED_RECIPIENTS,
    _addresses,
)

CHUNK = 50


class MoveRefused(Exception):
    """Nothing (more) is moved; the text says why."""


@dataclass
class MovePlan:
    folder: str
    destination: str
    applied: bool = False
    creates: bool = False
    asked: int = 0
    uidvalidity: str = ""
    to_move: list[int] = field(default_factory=list)
    moved: list[int] = field(default_factory=list)
    protected: list[int] = field(default_factory=list)
    missing: list[int] = field(default_factory=list)
    error: str = ""

    def as_dict(self) -> dict:
        lists = ("to_move", "moved", "protected", "missing")
        return {
            name: len(value) if name in lists else value
            for name, value in self.__dict__.items()
        }


def _records(plan: MovePlan, uids, hashes: dict[int, str], status: str) -> list[dict]:
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    return [
        {
            "at": now,
            "action": "move-mail",
            "status": status,
            "mailbox": plan.folder,
            "uidvalidity": plan.uidvalidity,
            "uid": uid,
            "folder": plan.destination,
            "message_id_sha256": hashes.get(uid, ""),
        }
        for uid in uids
    ]


def _exists(client, folder: str) -> bool:
    return client.select(quote_mailbox(folder), readonly=True)[0] == "OK"


def _ensure(client, folder: str, exists: bool) -> None:
    """Make one folder if needed and subscribe it (mail programs show subscribed ones only).

    An existing folder is subscribed again: an earlier run may have failed in between.
    """
    client.approve_create(folder)
    try:
        for command in (
            (client.subscribe,) if exists else (client.create, client.subscribe)
        ):
            if command(quote_mailbox(folder))[0] != "OK":
                raise MoveRefused(f"folder {folder!r} could not be created")
    finally:
        client.revoke_create()


def _hashes_in(client, folder: str) -> Counter:
    """How often each Message-ID is in ``folder`` (EXAMINE only)."""
    if client.select(quote_mailbox(folder), readonly=True)[0] != "OK":
        raise MoveRefused(f"folder {folder!r} does not exist or cannot be opened")
    return Counter(item.message_id_sha256 for item in _metadata(client))


def _move(client, plan: MovePlan, hashes, before: Counter, log_path: Path) -> None:
    """Move in small chunks; a mail counts as moved when both folders say so."""
    append_archive_log(log_path, _records(plan, plan.to_move, hashes, "moving"))
    try:
        for start in range(0, len(plan.to_move), CHUNK):
            chunk = plan.to_move[start : start + CHUNK]
            client.approve_move(chunk, plan.destination, plan.folder)
            if client.select(quote_mailbox(plan.folder), readonly=False)[0] != "OK":
                raise MoveRefused("the folder could not be opened for moving")
            if _response(client, "UIDVALIDITY") != plan.uidvalidity:
                raise MoveRefused("the folder was renumbered while moving")
            status, _ = client.uid(
                "MOVE", ",".join(map(str, chunk)), quote_mailbox(plan.destination)
            )
            if status != "OK":
                raise MoveRefused("UID MOVE failed")
    finally:
        client.revoke_move()
        arrived = _hashes_in(client, plan.destination) - before
        if client.select(quote_mailbox(plan.folder), readonly=True)[0] != "OK":
            raise MoveRefused("the source folder could not be read back")
        left = {item.uid for item in _metadata(client)}
        for uid in plan.to_move:
            if uid not in left and arrived[hashes[uid]] > 0:
                arrived[hashes[uid]] -= 1
                plan.moved.append(uid)
        rest = sorted(set(plan.to_move) - set(plan.moved))
        append_archive_log(
            log_path,
            _records(plan, plan.moved, hashes, "moved")
            + _records(plan, rest, hashes, "not-confirmed"),
        )
    if rest:
        raise MoveRefused(f"{len(rest)} mails are not confirmed in the destination")


def move_mails(
    client,
    *,
    folder: str,
    destination: str,
    uids: Iterable[int],
    uidvalidity: str,
    apply: bool = False,
    limit: int | None = None,
    log_path: Path | None = None,
    create: bool = False,
) -> MovePlan:
    """Plan (with ``apply=True``: perform) the move of ``uids`` to ``destination``.

    ``client`` must be the guarded client; both names are spelled as the server
    spells them. With ``create`` a destination that does not exist is made and
    subscribed first; otherwise both must exist. ``uidvalidity`` is the numbering under which the mails were listed; a folder renumbered
    since is refused. A mail without Message-ID or one that names a protected
    address stays where it is. Only UID MOVE is used, so a mail is never in no
    folder; flags stay. What counts as moved is what a second read of both
    folders shows. Undo: the same call with the folders exchanged, for the
    Message-IDs of the log.
    """
    if not is_guarded(client):
        raise MoveRefused("moving needs the guarded IMAP client")
    if folder == destination:
        raise MoveRefused("source and destination are the same folder")
    if apply and log_path is None:
        raise MoveRefused("an applied run needs a log path")
    wanted = sorted({int(uid) for uid in uids})
    plan = MovePlan(folder, destination, applied=apply, asked=len(wanted))
    try:
        if apply:
            append_archive_log(Path(log_path), [])  # fail before any change
            if "MOVE" not in server_capabilities(client):
                raise MoveRefused("the server does not offer MOVE")
        if client.select(quote_mailbox(folder), readonly=True)[0] != "OK":
            raise MoveRefused(f"folder {folder!r} could not be opened")
        plan.uidvalidity = _response(client, "UIDVALIDITY")
        if not uidvalidity or uidvalidity != plan.uidvalidity:
            raise MoveRefused("the folder was renumbered since the mails were listed")
        items = {item.uid: item for item in _metadata(client)}
        hashes = {}
        for uid in wanted:
            item = items.get(uid)
            if item is None:
                plan.missing.append(uid)
            elif (
                _addresses(item.header, *_ADDRESS_HEADERS) & PROTECTED_RECIPIENTS
                or not item.message_id
            ):
                plan.protected.append(uid)
            else:
                plan.to_move.append(uid)
                hashes[uid] = item.message_id_sha256
        if limit is not None:
            plan.to_move = plan.to_move[: max(0, limit)]
        # Only now, with a valid source and a mail left to move, may a folder be made.
        exists = _exists(client, destination)
        if not exists and not create:
            raise MoveRefused(f"folder {destination!r} does not exist")
        plan.creates = not exists and bool(plan.to_move)
        if apply and plan.to_move:
            if create:
                _ensure(client, destination, exists)
            before = _hashes_in(client, destination)
            _move(client, plan, hashes, before, Path(log_path))
    except (
        MoveRefused,
        TagRefused,
        ArchiveRefused,
        imaplib.IMAP4.error,
        PermissionError,
        OSError,
    ) as exc:
        plan.error = f"{type(exc).__name__}: {exc}"
    finally:
        client.revoke_move()
    return plan


def describe_move(plan: MovePlan) -> str:
    """One line with counts; no subject and no address."""
    count = len(plan.moved) if plan.applied else len(plan.to_move)
    done = "moved" if plan.applied else "would move (dry run)"
    line = f"{plan.folder} -> {plan.destination}: {plan.asked} asked, {done}: {count}"
    if plan.creates:
        line += ", new folder"
    if plan.missing:
        line += f", not there: {len(plan.missing)}"
    if plan.protected:
        line += f", left alone: {len(plan.protected)}"
    return line + (f", ERROR {plan.error}" if plan.error else "")


# EOF
