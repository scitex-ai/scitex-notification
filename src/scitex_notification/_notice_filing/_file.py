#!/usr/bin/env python3
"""Move delivered agent notices from INBOX into their subfolder (UID MOVE only)."""

from __future__ import annotations

import datetime as dt
import imaplib
import re
from dataclasses import dataclass, field
from email.utils import getaddresses
from pathlib import Path

from .._imap_archiver._guard import is_guarded, quote_mailbox
from .._imap_archiver._move import append_archive_log, server_capabilities
from .._imap_archiver._select import ArchiveCandidate, parse_fetch_metadata
from .._imap_archiver._trash import ArchiveRefused, decode_mailbox_name
from .._imap_drafts._mailbox import _entries_with_delimiter
from .._imap_drafts._place import PROTECTED_RECIPIENTS, message_id_hash
from ._config import KEEP_IN_INBOX, FilingConfig, resolve_folder
from ._parent import FilingFolders, FilingRefused, find_filing_folders

INBOX = "INBOX"
CHUNK = 200
FETCH_ITEMS = (
    "(UID FLAGS INTERNALDATE BODY.PEEK[HEADER.FIELDS "
    "(MESSAGE-ID FROM SENDER REPLY-TO TO CC BCC SUBJECT)])"
)
_ADDRESS = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,255}")
# The notice client's From display name: "SciTeX Agent (<agent>)".
_AGENT = re.compile(r"\(([A-Za-z0-9._@:-]{1,128})\)\s*$")
# The subject of a notice that asks him something.
_QUESTION = re.compile(r"\b(?:NEEDS-YOU|AWAITING-OPERATOR)\b")
_ADDRESS_HEADERS = ("From", "Sender", "Reply-To", "To", "Cc", "Bcc")


@dataclass(frozen=True)
class FiledNotice:
    """One notice and where it goes; no subject, address or body is kept."""

    uid: int
    agent: str
    folder: str  # relative to the filing parent
    destination: str = field(repr=False)  # raw (wire) name
    message_id_sha256: str = ""


@dataclass
class FilingPlan:
    """What a filing run found, would move, and (when applied) moved."""

    enabled: bool
    parent: str = ""
    folders: list[str] = field(default_factory=list)
    uidvalidity: str = ""
    to_move: list[FiledNotice] = field(default_factory=list)
    skipped: dict[str, list[int]] = field(default_factory=dict)
    seen: frozenset[str] = frozenset()  # Message-ID hashes of every notice examined
    applied: bool = False
    moved: list[FiledNotice] = field(default_factory=list)
    error: str | None = None
    log_path: str | None = None

    def as_dict(self) -> dict:
        def rows(items):
            return [
                {
                    "uid": item.uid,
                    "agent": item.agent,
                    "folder": item.folder,
                    "message_id_sha256": item.message_id_sha256,
                }
                for item in items
            ]

        return {
            "enabled": self.enabled,
            "parent": self.parent,
            "folders": self.folders,
            "uidvalidity": self.uidvalidity,
            "applied": self.applied,
            "to_move": rows(self.to_move),
            "moved": rows(self.moved),
            "skipped": {k: len(v) for k, v in sorted(self.skipped.items())},
            "error": self.error,
        }


def _addresses(header, *names: str) -> set[str]:
    fields = []
    for name in names:
        fields += [str(value) for value in header.get_all(name, [])]
    return {
        address.strip().lower() for _name, address in getaddresses(fields) if address
    }


def notice_agent(header, sender: str) -> str | None:
    """The agent named in the From display name; ``None`` if From is not ``sender``.

    The single From address must be exactly ``sender`` or its plus form
    ``<name>+<agent>@<domain>``. A notice sent without an agent name gives
    ``""``.
    """
    pairs = getaddresses([str(value) for value in header.get_all("From", [])])
    if len(pairs) != 1:
        return None
    local, _, domain = pairs[0][1].strip().lower().rpartition("@")
    if f"{local.partition('+')[0]}@{domain}" != sender.lower():
        return None
    match = _AGENT.search(pairs[0][0].strip())
    return match.group(1) if match else ""


def _skip_reason(item: ArchiveCandidate, sender, owner, oldest) -> str | None:
    if item.has_flag("\\Deleted"):
        return "deleted"
    if _addresses(item.header, *_ADDRESS_HEADERS) & PROTECTED_RECIPIENTS:
        return "protected-address"
    if notice_agent(item.header, sender) is None:
        return "not-from-the-notice-sender"
    if owner.lower() not in _addresses(item.header, "To", "Cc"):
        return "not-addressed-to-the-mailbox-owner"
    if oldest is not None and (item.internaldate is None or item.internaldate < oldest):
        return "older-than-backlog-days"
    return None


def _wait_reason(item: ArchiveCandidate, config: FilingConfig, now) -> str | None:
    """Why a notice that could be filed stays in INBOX for now."""
    if config.only_seen and not item.has_flag("\\Seen"):
        return "not-read-yet"
    if config.min_age_hours:
        newest = now - dt.timedelta(hours=config.min_age_hours)
        if item.internaldate is None or item.internaldate > newest:
            return "too-new"
    if config.keep_open_questions:
        if item.has_flag("\\Flagged"):
            return "flagged"
        question = _QUESTION.search(str(item.header.get("Subject", "")))
        if question and not item.has_flag("\\Answered"):
            return "question-without-answer"
    return None


def plan_filing(
    candidates,
    config: FilingConfig,
    folders: FilingFolders,
    *,
    sender: str,
    owner: str,
    now: dt.datetime | None = None,
) -> tuple[list[FiledNotice], dict[str, list[int]]]:
    """Split candidates into (notices to move, skipped UIDs by reason). Pure.

    A notice moves only when its single From address is ``sender``, To/Cc
    names ``owner``, no address header names a protected address, it is not
    ``\\Deleted``, it arrived within ``backlog_days`` (0 = no limit), the
    knob names a folder for it, and that folder exists under the parent.
    At most ``max_messages`` move per run, oldest first. The knob can make it
    wait: ``only_seen``, ``min_age_hours`` since arrival, and
    ``keep_open_questions`` (a flagged notice, or one that asks something and
    was not answered, stays in INBOX).

    The From header is not authenticated (no SPF/DKIM/DMARC check): a
    forged notice is filed like a real one. Filing only moves it to an
    existing subfolder of the parent; see the skill leaf for the caveat.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    oldest = (
        now - dt.timedelta(days=config.backlog_days) if config.backlog_days else None
    )
    to_move: list[FiledNotice] = []
    skipped: dict[str, list[int]] = {}
    for item in sorted(candidates, key=lambda c: c.uid):
        reason = _skip_reason(item, sender, owner, oldest)
        reason = reason or _wait_reason(item, config, now)
        destination = None
        if reason is None:
            agent = notice_agent(item.header, sender) or ""
            folder = resolve_folder(config, agent, str(item.header.get("Subject", "")))
            if folder == KEEP_IN_INBOX:
                reason = "kept-in-inbox-by-config"
            else:
                destination = folders.find(folder)
                if destination is None:
                    reason = f"no-such-folder:{folder}"
                elif len(to_move) >= config.max_messages:
                    reason = "over-max-messages"
        if reason is not None:
            skipped.setdefault(reason, []).append(item.uid)
            continue
        to_move.append(
            FiledNotice(item.uid, agent, folder, destination, item.message_id_sha256)
        )
    return to_move, skipped


def _check_address(value: str, what: str) -> str:
    if not _ADDRESS.fullmatch(value or ""):
        raise FilingRefused(f"{what} is not a plain email address")
    return value


def _list_folders(client, parent_name: str) -> FilingFolders:
    status, lines = client.list()
    if status != "OK":
        raise FilingRefused("the server did not answer LIST")
    return find_filing_folders(lines, parent_name)


def list_filing_folders(client, parent_name: str) -> FilingFolders:
    """The filing parent and its subfolders (LIST only; no folder is opened)."""
    if not is_guarded(client):
        raise FilingRefused("filing needs the guarded IMAP client")
    return _list_folders(client, parent_name)


def list_all_folder_names(client) -> list[dict]:
    """Every folder name the server lists: one ``LIST "" "*"`` and nothing else.

    For finding how the server spells the filing parent before it is pinned.
    Each entry is the name as the server sent it (``raw``: modified UTF-7,
    with the hierarchy delimiter in it) and its decoded form (``name``). No
    folder is opened and no count, flag or message is asked for.
    """
    if not is_guarded(client):
        raise FilingRefused("filing needs the guarded IMAP client")
    status, lines = client.list()
    if status != "OK":
        raise FilingRefused("the server did not answer LIST")
    return [
        {"name": decode_mailbox_name(raw), "raw": raw}
        for _flags, _delimiter, raw in _entries_with_delimiter(lines)
    ]


def _candidates(client, sender: str, backlog_days: int, now) -> list[ArchiveCandidate]:
    # The domain finds the plus form too; notice_agent() decides afterwards.
    criteria = ["UNDELETED", "FROM", f'"@{sender.rpartition("@")[2]}"']
    if backlog_days:
        since = now - dt.timedelta(days=backlog_days + 1)
        criteria += ["SINCE", imaplib.Time2Internaldate(since)[1:12]]
    status, data = client.uid("SEARCH", None, *criteria)
    if status != "OK":
        raise FilingRefused("UID SEARCH failed")
    uids = sorted(int(x) for x in (data[0] or b"").split())
    found: list[ArchiveCandidate] = []
    for start in range(0, len(uids), CHUNK):
        chunk = ",".join(map(str, uids[start : start + CHUNK]))
        status, data = client.uid("FETCH", chunk, FETCH_ITEMS)
        if status != "OK":
            raise FilingRefused("UID FETCH failed")
        found.extend(parse_fetch_metadata(data))
    return found


def _records(plan: FilingPlan, items, status: str) -> list[dict]:
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    return [
        {
            "at": now,
            "action": "file-notice",
            "status": status,
            "mailbox": INBOX,
            "uidvalidity": plan.uidvalidity,
            "uid": item.uid,
            "agent": item.agent,
            "folder": f"{plan.parent}/{item.folder}",
            "message_id_sha256": item.message_id_sha256,
        }
        for item in items
    ]


def _apply(client, plan: FilingPlan, log_path: Path) -> None:
    """UID MOVE each folder's notices; stop at the first failure (the rest stay)."""
    plan.applied, plan.log_path = True, str(log_path)
    append_archive_log(log_path, _records(plan, plan.to_move, "moving"))
    by_destination: dict[str, list[FiledNotice]] = {}
    for item in plan.to_move:
        by_destination.setdefault(item.destination, []).append(item)
    try:
        for destination, items in by_destination.items():
            uids = sorted(item.uid for item in items)
            client.approve_move(uids, destination)
            status, _ = client.uid(
                "MOVE", ",".join(map(str, uids)), quote_mailbox(destination)
            )
            if status != "OK":
                raise FilingRefused(
                    f"UID MOVE into {decode_mailbox_name(destination)!r} failed"
                )
            plan.moved.extend(items)
    except (FilingRefused, imaplib.IMAP4.error, OSError) as exc:
        plan.error = f"{type(exc).__name__}: {exc}"
    finally:
        done = {item.uid for item in plan.moved}
        rest = [item for item in plan.to_move if item.uid not in done]
        append_archive_log(
            log_path,
            _records(plan, plan.moved, "moved") + _records(plan, rest, "not-moved"),
        )


def file_notices(
    client,
    config: FilingConfig,
    *,
    parent: str,
    sender: str,
    owner: str,
    apply: bool = False,
    log_path: Path | None = None,
    now: dt.datetime | None = None,
) -> FilingPlan:
    """Plan (and with ``apply=True`` perform) one filing run on a logged-in client.

    ``client`` must be the guarded client. ``parent`` is the name of the one
    folder notices may be filed under (see :func:`find_filing_folders`);
    ``sender`` is the notice sender's address and ``owner`` the mailbox
    owner's. Only INBOX is opened: EXAMINE for a dry run, SELECT to apply.
    The only write is ``UID MOVE`` of the planned UIDs into an existing
    subfolder of ``parent``: the guard refuses COPY, STORE, EXPUNGE, APPEND
    and any other destination, and no folder is created. A server without
    MOVE is refused. A failed MOVE leaves that notice in INBOX and is
    reported in ``error``; nothing is retried, deleted or duplicated.
    With ``config.enabled`` false nothing is contacted. End the session
    with LOGOUT, never CLOSE.
    """
    if not config.enabled:
        return FilingPlan(enabled=False)
    if not is_guarded(client):
        raise FilingRefused("filing needs the guarded IMAP client")
    if apply and log_path is None:
        raise FilingRefused("an applied filing needs a log path")
    sender, owner = _check_address(sender, "sender"), _check_address(owner, "owner")
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        capabilities = server_capabilities(client)
    except ArchiveRefused as exc:
        raise FilingRefused(str(exc)) from None
    if apply and "MOVE" not in capabilities:
        raise FilingRefused("the server does not offer MOVE; nothing is moved")
    folders = _list_folders(client, parent)
    plan = FilingPlan(
        enabled=True, parent=folders.parent_display, folders=sorted(folders.children)
    )
    if apply:  # a write session: SELECT is allowed, no UID is approved yet
        append_archive_log(Path(log_path), [])  # fail before any change
        client.approve_move((), folders.parent)
    try:
        if client.select(INBOX, readonly=not apply)[0] != "OK":
            raise FilingRefused("INBOX could not be opened")
        value = (client.response("UIDVALIDITY")[1] or [b""])[-1]
        plan.uidvalidity = value.decode() if isinstance(value, bytes) else str(value)
        candidates = _candidates(client, sender, config.backlog_days, now)
        plan.seen = frozenset(
            message_id_hash(c.message_id) for c in candidates if c.message_id
        )
        plan.to_move, plan.skipped = plan_filing(
            candidates, config, folders, sender=sender, owner=owner, now=now
        )
        if apply and plan.to_move:
            _apply(client, plan, Path(log_path))
    finally:
        client.revoke_move()
    return plan


def describe_filing(plan: FilingPlan) -> list[str]:
    """Human-readable lines: UID, agent and folder only."""
    if not plan.enabled:
        return ["notice filing is disabled (notification.notice_filing.enabled)"]
    items = plan.moved if plan.applied else plan.to_move
    lines = [
        f"parent: {plan.parent} | subfolders: {', '.join(plan.folders) or '(none)'}",
        f"{'moved' if plan.applied else 'would move (dry run)'}: {len(items)}",
    ]
    for reason, uids in sorted(plan.skipped.items()):
        lines.append(f"skipped ({reason}): {len(uids)}")
    for item in items:
        lines.append(
            f"  uid {item.uid} | {item.agent or '(no agent)'} -> {item.folder} "
            f"| msgid sha256:{item.message_id_sha256[:12] or '-'}"
        )
    if plan.error:
        lines.append(f"error: {plan.error} (unmoved notices stay in INBOX)")
    return lines


# EOF
