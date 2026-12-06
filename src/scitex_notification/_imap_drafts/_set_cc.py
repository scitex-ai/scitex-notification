#!/usr/bin/env python3
"""Set the Cc header of an existing draft; the body and schedule stay as they are.

IMAP cannot edit a stored message, so the draft is replaced: the same bytes
with only the Cc header changed are appended to the same folder with the
same flags and internal date, the copy is read back and checked, and only
then is the original moved to Trash (:mod:`._to_trash`). Nothing is sent,
and no ``X-Send-Later-*`` header is added, changed or removed, so this
cannot schedule or reschedule a message.
"""

from __future__ import annotations

import datetime as dt
import email
import email.policy
import imaplib
import re
from email.utils import getaddresses

from .._imap_archiver._guard import quote_mailbox
from .._imap_archiver._move import append_archive_log
from ._mailbox import DraftRefused
from ._message import format_recipients, parse_recipients, show_recipients
from ._place import (
    _APPENDUID,
    PROTECTED_RECIPIENTS,
    SEND_LATER_FOLDER,
    _check_log,
    _examine,
    _require_guard,
    message_id_hash,
)
from ._send_later import send_later_schedule
from ._splice import body_sha256, send_later_fields, splice_cc
from ._to_trash import (
    fetch_flags,
    fetch_internaldate,
    fetch_one,
    fetch_size,
    header_text,
    inspect_draft,
    move_verified,
    refuse_protected_party,
    resolve_target,
    search_message_id,
)

MAX_SET_CC_BYTES = 50 * 2**20
# For a moment the original and its copy both sit in the folder. A message
# Send Later is about to send is left alone, so it cannot go out twice.
SEND_SOON_MARGIN = dt.timedelta(minutes=10)
_FULL_ITEMS = "(UID FLAGS INTERNALDATE RFC822.SIZE BODY.PEEK[])"
_INTERNALDATE = re.compile(r"\d{1,2}-[A-Za-z]{3}-\d{4} \d\d:\d\d:\d\d [+-]\d{4}")
_SYSTEM_FLAGS = ("\\draft", "\\seen", "\\answered", "\\flagged")


def _system(flags) -> set[str]:
    return {f.lower() for f in flags} & set(_SYSTEM_FLAGS)


def _view(raw: bytes) -> dict:
    message = email.message_from_bytes(raw, policy=email.policy.default)
    return {
        "to": header_text(message, "To"),
        "cc": header_text(message, "Cc"),
        "send_later": send_later_schedule(message),
    }


def _cc_addresses(raw: bytes) -> list[str]:
    message = email.message_from_bytes(raw, policy=email.policy.compat32)
    values = [str(value) for value in message.get_all("Cc", [])]
    return [address for _name, address in getaddresses(values)]


def _send_time_note(schedule: dict | None, now: dt.datetime) -> str | None:
    """Why a scheduled draft must not be replaced right now, or ``None``."""
    if schedule is None:
        return None
    if schedule["at"] is None:
        return "its Send Later time cannot be read, so how soon it is sent is unknown"
    if dt.datetime.fromisoformat(schedule["at"]) <= now + SEND_SOON_MARGIN:
        return (
            "Send Later sends it within "
            f"{int(SEND_SOON_MARGIN.total_seconds() // 60)} minutes (or it is overdue); "
            "a copy placed now could be sent twice"
        )
    return None


def _read_original(client, uid: int, mailbox: str) -> tuple[bytes, tuple, str]:
    """``(raw message, flags, internal date)`` of the draft; refused when unsafe."""
    found = fetch_one(client, uid, _FULL_ITEMS)
    if found is None:
        raise DraftRefused(f"no message with UID {int(uid)} in {mailbox!r}")
    meta, raw = found
    size = fetch_size(meta)
    if size is not None and size > MAX_SET_CC_BYTES:
        raise DraftRefused(f"the draft is larger than {MAX_SET_CC_BYTES} bytes")
    if size is not None and size != len(raw):
        raise DraftRefused("the draft was not read whole; nothing is written")
    flags = fetch_flags(meta)
    if "\\deleted" in {f.lower() for f in flags}:
        raise DraftRefused("the draft is flagged \\Deleted; it is left alone")
    internaldate = fetch_internaldate(meta)
    if not _INTERNALDATE.fullmatch(internaldate):
        raise DraftRefused("the server gave no usable INTERNALDATE for the draft")
    return raw, flags, internaldate


def _append_copy(client, target, raw: bytes, flags, internaldate: str, item) -> int:
    """APPEND the copy to the source folder; return its UID (0: not found)."""
    before = search_message_id(client, item.message_id)
    client.approve_draft_append(target.source_raw, flags=flags)
    try:
        status, data = client.append(
            quote_mailbox(target.source_raw),
            "(" + " ".join(flags) + ")" if flags else "",
            f'"{internaldate}"',
            raw,
        )
    finally:
        client.revoke_draft_append()
    if status != "OK":
        raise DraftRefused("the server refused APPEND; nothing was changed")
    match = _APPENDUID.search(b" ".join(d for d in data if isinstance(d, bytes)))
    if match:
        return int(match.group(2))
    _examine(client, target.source_raw)  # no UIDPLUS: the one UID that is new
    return max(search_message_id(client, item.message_id) - before, default=0)


def _check_copy(client, uid: int, new_raw: bytes, original: bytes, flags, pairs):
    """Read the copy back; return the named checks (all must hold)."""
    found = fetch_one(client, uid, _FULL_ITEMS) if uid else None
    if found is None:
        return {"copy_found": False}
    meta, stored = found
    try:
        checks = {
            "copy_found": True,
            "cc_round_trip": _cc_addresses(stored) == [a for _n, a in pairs],
            "send_later_unchanged": send_later_fields(stored)
            == send_later_fields(original),
            "body_sha256_equal": body_sha256(stored) == body_sha256(original),
            "flags_kept": _system(fetch_flags(meta)) == _system(flags),
        }
    except DraftRefused:
        return {"copy_found": True, "readable": False}
    checks["bytes_identical"] = stored == new_raw  # reported, not required
    return checks


def _passed(checks: dict) -> bool:
    return all(value for key, value in checks.items() if key != "bytes_identical")


def set_draft_cc(
    client,
    mailbox: str,
    uid: int,
    cc,
    *,
    apply: bool = False,
    log_path=None,
    send_later_folder: str = SEND_LATER_FOLDER,
    uidvalidity: int | None = None,
    now: dt.datetime | None = None,
) -> dict:
    """Plan (and with ``apply=True`` perform) setting one draft's Cc header.

    ``mailbox`` is the Drafts folder or its Send Later subfolder; ``cc`` is
    written like ``build_draft(cc=...)`` and replaces any Cc the draft has.
    Only the Cc header changes (:func:`splice_cc`): the body bytes, every
    other header, the flags and the internal date are kept, so a message
    scheduled with Send Later keeps its ``X-Send-Later-*`` headers exactly.

    Applied, in this order: APPEND the copy to the same folder; read it
    back and check it (Cc addresses, ``X-Send-Later-*`` fields, body
    SHA-256, flags); move the original to Trash with
    :func:`move_verified`. When a check fails nothing is removed: both
    copies stay, ``replaced`` is ``False`` and ``error`` says which UIDs
    they are.

    Refused before any write (DraftRefused): an invalid or protected Cc
    address, a draft naming a protected address, a draft with bare CR or LF
    line ends (it could not be stored again byte for byte), one flagged
    ``\\Deleted``, one Send Later sends within ``SEND_SOON_MARGIN``, and a
    server on which the original could not be moved to Trash afterwards.
    """
    _require_guard(client)
    pairs = parse_recipients(cc, "cc")
    format_recipients(pairs, "cc")
    if {address.lower() for _name, address in pairs} & PROTECTED_RECIPIENTS:
        raise DraftRefused("cc names a protected address; nothing is changed")
    now = now or dt.datetime.now(dt.timezone.utc)
    if apply:
        if log_path is None:
            raise DraftRefused("an applied change needs a log path")
        log_path = _check_log(log_path)
    target = resolve_target(client, mailbox, send_later_folder)
    found = _examine(client, target.source_raw)
    if uidvalidity is not None and found != int(uidvalidity):
        raise DraftRefused(
            f"UIDVALIDITY of {mailbox!r} is {found}, not {uidvalidity}; "
            "the UID may name another message"
        )
    item = inspect_draft(client, uid, mailbox)
    original, flags, internaldate = _read_original(client, uid, mailbox)
    refuse_protected_party(
        email.message_from_bytes(original, policy=email.policy.default)
    )
    if imaplib.MapCRLF.sub(imaplib.CRLF, original) != original:
        raise DraftRefused(
            "the draft has bare CR or LF line ends; it cannot be stored again "
            "byte for byte, so nothing is changed"
        )
    new_raw = splice_cc(original, pairs)
    before, after = _view(original), _view(new_raw)
    note = _send_time_note(before["send_later"], now)
    result = {
        "mailbox": target.source,
        "uid": int(uid),
        "uidvalidity": found,
        "subject": item.subject,
        "before": before,
        "after": {**after, "cc_as_given": show_recipients(pairs)},
        "body_sha256": body_sha256(original),
        "flags": list(flags),
        "internaldate": internaldate,
        "bytes": {"before": len(original), "after": len(new_raw)},
        "send_time_note": note,
        "applied": apply,
    }
    if not apply:
        return result
    if note:
        raise DraftRefused(f"UID {int(uid)} is left alone: {note}")
    new_uid = _append_copy(client, target, new_raw, flags, internaldate, item)
    record = {
        "at": now.isoformat(),
        "action": "set-cc",
        "mailbox": target.source,
        "uidvalidity": found,
        "uid": int(uid),
        "new_uid": new_uid,
        "message_id_sha256": message_id_hash(item.message_id),
        "body_sha256": result["body_sha256"],
    }
    _examine(client, target.source_raw)
    checks = _check_copy(client, new_uid, new_raw, original, flags, pairs)
    result.update(new_uid=new_uid, checks=checks, replaced=False, error=None)
    both = (
        f"both copies are in {target.source!r}: the original UID {int(uid)} and "
        f"the copy UID {new_uid}; check them before either is sent"
    )
    if not _passed(checks):
        result["error"] = f"the copy failed its checks; nothing was removed; {both}"
        append_archive_log(log_path, [{**record, "status": "copy-unverified"}])
        return result
    append_archive_log(log_path, [{**record, "status": "copy-verified"}])
    try:
        moved = move_verified(
            client, target, [item], found, log_path, action="set-cc-trash-original"
        )
    except (DraftRefused, PermissionError, imaplib.IMAP4.error, OSError) as exc:
        result["error"] = (
            f"the original was not moved to Trash ({type(exc).__name__}: {exc}); {both}"
        )
        return result
    result["original"] = moved[0]
    result["trash"] = target.trash
    result["replaced"] = bool(moved[0]["verified"])
    if not result["replaced"]:
        result["error"] = f"the move of the original could not be verified; {both}"
    return result


# EOF
