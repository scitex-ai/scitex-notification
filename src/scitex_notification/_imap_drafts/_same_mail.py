#!/usr/bin/env python3
"""What has this recipient already got from us, or was about to get?

A client who receives the same thing twice, or one mail after the other,
stops reading them. So before a draft is placed, Sent, Trash, Drafts and its
Send Later subfolder are searched for every address in its To and Cc, over
the last 90 days, whatever the subject. A mail that is the same one refuses
the draft; any other one has to be looked at first.

Read-only: EXAMINE, ``UID SEARCH HEADER`` and ``BODY.PEEK``. A folder or a
mail that cannot be read refuses the draft: silence is not an answer.
"""

from __future__ import annotations

import datetime as dt
import email
import email.policy
import hashlib
import json
import re
import unicodedata
from dataclasses import asdict, dataclass
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path

from .._imap_archiver._trash import (
    ArchiveRefused,
    decode_mailbox_name,
    find_trash_mailbox,
    list_entries,
)
from ._mailbox import DraftRefused, find_drafts_mailbox, find_drafts_subfolder
from ._new_text import ALIKE, case_marks, likeness, new_text, plain_text

# Used when the server marks no folder \\Sent; one of them must exist, not more.
SENT_FALLBACK_NAMES = ("Sent", "Sent Items", "Sent Messages", "INBOX.Sent", "送信済み")
DAYS = 90
# The text stands at the front of a mail; attachments behind it are not read.
READ_BYTES = 128 * 1024
FIRST_LINES = 160
_PREFIX = re.compile(
    r"^\s*(?:(?:re|fwd?|aw|sv|返信|転送)\s*(?:\[\d+\])?\s*[:：]\s*)+", re.I
)
_FETCH_UID = re.compile(rb"\bUID (\d+)")
_FETCH_DATE = re.compile(rb'INTERNALDATE "([^"]+)"')
_QUOTABLE = re.compile(r"[\x21\x23-\x5b\x5d-\x7e]+")
_SECRET = re.compile(
    r"パスワード|パスコード|パスフレーズ|暗証|認証コード|確認コード|合言葉|解凍|鍵|キーは"
    r"|pass ?(?:word|code|phrase|wd)|(?<![a-z])(?:pass|pwd?|pin|otp)(?![a-z])",
    re.I,
)
_ADDRESS = re.compile(r"[^\s<>\"'(),;:\[\]]+@[^\s<>\"'(),;:\[\]]+")
NOT_SHOWN = "(not shown)"


@dataclass(frozen=True)
class FoundMail:
    """A mail of the same recipient. ``why`` is empty unless it is the same mail."""

    mailbox: str
    uid: int
    date: str
    subject: str
    alike: int  # percent
    text_of_a_mail_not_an_order: str
    why: str

    def as_dict(self) -> dict:
        return asdict(self)


class MailsFound(DraftRefused):
    """The recipient has mails already. ``same``: the draft is one of them."""

    def __init__(self, found: list[FoundMail]):
        self.found = found
        self.same = [f for f in found if f.why]
        self.seen = seen_code(found)
        if self.same:
            listed = "; ".join(
                f"{f.mailbox} UID {f.uid} ({f.date}): {f.why}" for f in self.same
            )
            text = (
                f"nothing was placed, this mail is already there: {listed}. Move a "
                "draft of yours that this one replaces to Trash first, but leave one "
                "that the mailbox owner wrote or changed and ask. Anything else "
                f"needs the owner's own word, together with the code {self.seen}"
            )
        else:
            text = (
                f"nothing was placed: {len(found)} mail(s) of the last {DAYS} days "
                "with a recipient of this draft. Read them; if this mail is still "
                f"needed, say why in one sentence and add the code {self.seen}"
            )
        super().__init__(text)


def seen_code(found: list[FoundMail]) -> str:
    """A code for exactly this list; it changes when a mail is added."""
    names = sorted(f"{f.mailbox}\t{f.uid}" for f in found)
    return hashlib.sha256("\n".join(names).encode()).hexdigest()[:8]


def plain_subject(subject: str) -> str:
    """``subject`` without reply prefixes, spaces and case."""
    return re.sub(r"\s+", "", _PREFIX.sub("", str(subject))).casefold()


def _raw(message, *names) -> list[str]:
    wanted = {n.lower() for n in names}
    return [str(v) for n, v in message.raw_items() if n.lower() in wanted]


def _addresses(message, *names) -> set[str]:
    """The addresses in these headers, from the text as written.

    The parsed headers raise ValueError on an encoded line break in a name,
    and the strict ``getaddresses`` answers nothing at all for a header it
    dislikes (``a@x <a@x>``). So everything shaped like an address counts too.
    """
    values = _raw(message, *names)
    try:
        pairs = getaddresses(values, strict=False)
    except TypeError:  # a Python without that option is not strict
        pairs = getaddresses(values)
    found = [a for _name, a in pairs if "@" in a] + _ADDRESS.findall(" ".join(values))
    return {a.strip().strip(".").lower() for a in found}


def _unclear(message, *names) -> bool:
    """A header with text in it, but nothing shaped like an address."""
    return any(v.strip() and not _ADDRESS.search(v) for v in _raw(message, *names))


def _date(message) -> str:
    """The date as this program writes it, not the sender's own words."""
    try:
        return parsedate_to_datetime(" ".join(_raw(message, "Date"))).isoformat()
    except (TypeError, ValueError, IndexError):
        return ""


def _text(message, name: str) -> str:
    try:
        return " ".join(str(message.get(name, "")).split())
    except ValueError:
        return " ".join(" ".join(_raw(message, name)).split())


def find_sent_mailbox(list_lines) -> str:
    """The raw name of the folder marked ``\\Sent``, else one well-known name."""
    entries = [
        ({f.lower() for f in flags}, name) for flags, name in list_entries(list_lines)
    ]
    wanted = {n.casefold() for n in SENT_FALLBACK_NAMES}
    found = [name for flags, name in entries if "\\sent" in flags] or [
        name
        for flags, name in entries
        if decode_mailbox_name(name).casefold() in wanted and "\\noselect" not in flags
    ]
    if len(found) != 1:
        raise DraftRefused(
            f"{len(found)} folders for sent mail found, expected one; it cannot be "
            "checked whether this mail was sent before"
        )
    return found[0]


def read_hidden(path: Path) -> tuple[str, ...] | None:
    """Domains and addresses whose text is never shown, one per line.

    ``None`` when there is no such file or nothing in it: then no text is
    shown at all.
    """
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return None
    names = (li.strip().lower() for li in lines if li.strip()[:1] not in ("", "#"))
    return tuple(names) or None


def own_moves(log_path: Path) -> set[str]:
    """Hashes of the drafts this tool itself moved to Trash, from its log."""
    try:
        lines = Path(log_path).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return set()
    moved = set()
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict) and record.get("status") == "moved":
            moved |= {record.get("message_id_sha256"), record.get("header_sha256")}
    return moved - {None, ""}


def _fetch(client, uids: list[int], items: str, step: int):
    """``(uid, metadata, bytes)`` of every one of ``uids``, else DraftRefused."""
    seen = set()
    for start in range(0, len(uids), step):
        chunk = ",".join(map(str, uids[start : start + step]))
        status, data = client.uid("FETCH", chunk, items)
        if status != "OK":
            raise DraftRefused("the server refused FETCH")
        data = list(data or [])
        for index, item in enumerate(data):
            if not isinstance(item, tuple):
                continue
            tail = data[index + 1] if index + 1 < len(data) else b""
            meta = item[0] + b" " + (tail if isinstance(tail, bytes) else b"")
            match = _FETCH_UID.search(meta)
            if match and int(match.group(1)) in uids:
                seen.add(int(match.group(1)))
                yield int(match.group(1)), meta, item[1]
    if len(seen) != len(uids):
        raise DraftRefused(f"{len(uids) - len(seen)} mail(s) could not be read")


def _recent(client, uids: list[int], since: dt.datetime) -> list[int]:
    items = "(UID INTERNALDATE BODY.PEEK[HEADER.FIELDS (DATE)])"
    keep = []
    for uid, meta, _raw_bytes in _fetch(client, uids, items, 200):
        match = _FETCH_DATE.search(meta)
        try:
            arrived = dt.datetime.strptime(
                match.group(1).decode().strip(), "%d-%b-%Y %H:%M:%S %z"
            )
        except (AttributeError, ValueError):
            keep.append(uid)  # no readable date: look at it
            continue
        if arrived >= since:
            keep.append(uid)
    return keep


def _is_own(message, raw: bytes, moves: set[str]) -> bool:
    ident = " ".join(_raw(message, "Message-ID")).strip()
    header = raw.split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n"
    marks = (ident.encode(), header) if ident else (header,)
    return bool({hashlib.sha256(mark).hexdigest() for mark in marks} & moves)


def find_mails(
    client,
    raw: bytes,
    *,
    examine,
    search_header,
    send_later_folder: str,
    owner: str,
    moves: set[str] = frozenset(),
    hidden: tuple[str, ...] | None = None,
    now: dt.datetime | None = None,
) -> list[FoundMail]:
    """Mails of the last 90 days to a recipient of the draft ``raw``.

    Addresses of the ``owner``'s own domain (a standing Cc) are not searched
    for, unless the draft has no other. A found mail is the same one
    (``why``) when it answers the same message, when it has the same subject
    and the draft is not the next answer in a thread, or when the new parts
    of both texts are at least 70 % alike (not when subject and case differ).
    In Trash a mail counts unless its sender is outside the owner's domain;
    one that this tool did not move there itself (``moves``, the log of this
    host) was thrown away by the mailbox owner.
    """
    draft = email.message_from_bytes(raw, policy=email.policy.default)
    everybody = _addresses(draft, "To", "Cc")
    domain = "@" + owner.strip().lower().rpartition("@")[2]
    addresses = {a for a in everybody if not a.endswith(domain)} or everybody
    if not addresses or _unclear(draft, "To", "Cc"):
        raise DraftRefused("a recipient of this draft cannot be read")
    if not all(_QUOTABLE.fullmatch(a) for a in addresses):
        raise DraftRefused("an address of this draft cannot be searched for")
    subject = plain_subject(_text(draft, "Subject"))
    parent = " ".join(_raw(draft, "In-Reply-To")).strip()
    text = plain_text(draft)
    since = (now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=DAYS)

    status, lines = client.list()
    if status != "OK":
        raise DraftRefused("the server did not answer LIST")
    drafts = find_drafts_mailbox(lines)[0]
    sent = find_sent_mailbox(lines)
    try:
        trash = find_trash_mailbox(lines)[0]
    except ArchiveRefused as exc:
        raise DraftRefused(str(exc)) from None
    child = find_drafts_subfolder(lines, drafts, send_later_folder)

    found = []
    for name in filter(None, (sent, trash, drafts, child)):
        examine(client, name)
        uids = {
            uid
            for address in addresses
            for header in ("To", "Cc")
            for uid in search_header(client, header, f'"{address}"')
        }
        if parent and _QUOTABLE.fullmatch(parent):
            uids |= set(search_header(client, "In-Reply-To", f'"{parent}"'))
        if not uids:
            continue
        recent = _recent(client, sorted(uids), since)
        items = f"(UID BODY.PEEK[]<0.{READ_BYTES}>)"
        for uid, _meta, part in _fetch(client, recent, items, 20):
            old = email.message_from_bytes(part, policy=email.policy.default)
            answers = bool(parent) and parent in _raw(old, "In-Reply-To")
            # SEARCH also finds an address that only contains the wanted one.
            unclear = _unclear(old, "To", "Cc")
            if not (answers or unclear or _addresses(old, "To", "Cc") & addresses):
                continue
            senders = _addresses(old, "From")
            if (
                name == trash
                and senders
                and not any(a.endswith(domain) for a in senders)
            ):
                continue  # a mail somebody wrote to us and that was thrown away
            found.append(
                _judge(
                    old,
                    part,
                    where=decode_mailbox_name(name),
                    uid=uid,
                    in_trash=name == trash,
                    thrown=name == trash and not _is_own(old, part, moves),
                    answers=answers,
                    same_subject=plain_subject(_text(old, "Subject")) == subject,
                    next_answer=bool(parent) and not answers,
                    text=text,
                    marks=case_marks(_text(draft, "Subject") + "\n" + new_text(text)),
                    hidden=None if unclear else hidden,
                )
            )
    return found


def _judge(
    old,
    part: bytes,
    *,
    where,
    uid,
    in_trash,
    thrown,
    answers,
    same_subject,
    next_answer,
    text,
    marks,
    hidden,
) -> FoundMail:
    """Compare one mail with the draft and say what may be shown of it."""
    try:
        old_text = plain_text(old)
    except (LookupError, ValueError, KeyError, AttributeError):
        old_text = None
    alike = likeness(text, old_text) if old_text else 0.0
    subject = _text(old, "Subject")
    old_marks = case_marks(subject + "\n" + new_text(old_text or ""))
    # The same request for two cases: the wording is one, the case is not.
    other_case = not same_subject and marks and old_marks and not marks & old_marks
    why = ""
    if alike >= ALIKE and not other_case:
        why = f"the text is {alike:.0%} alike"
    elif answers:
        why = "it answers the same message"
    elif same_subject and not next_answer:
        why = "same recipient and subject"
    if why and thrown:
        why += ", and the mailbox owner threw it away (or this tool moved it on another host)"
    elif in_trash:
        why = ""  # moved there by this tool: replaced, so only shown
    parties = _addresses(old, "From", "To", "Cc", "Bcc", "Reply-To")
    shown_subject = NOT_SHOWN
    if old_text is None:
        shown = "(the text cannot be read)"
    elif hidden is None or any(a.endswith(tuple(hidden)) for a in parties if hidden):
        shown = "(text not shown: this recipient's mails are compared only)"
    elif _SECRET.search(unicodedata.normalize("NFKC", subject + "\n" + old_text)):
        shown = "(text not shown: it names a password or code)"
    else:
        shown = " ".join(new_text(old_text).split())[:FIRST_LINES]
        shown_subject = subject
    return FoundMail(
        where, uid, _date(old), shown_subject, round(alike * 100), shown, why
    )


# EOF
