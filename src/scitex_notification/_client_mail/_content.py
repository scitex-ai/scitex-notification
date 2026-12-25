#!/usr/bin/env python3
"""The text and the attachments of one message; nothing is ever opened or run."""

from __future__ import annotations

import datetime as dt
import email
import email.policy
import html.parser
import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path

from .._attachments import (
    MAX_ATTACHMENT_BYTES,
    MAX_TOTAL_ATTACHMENT_BYTES,
    sanitize_filename,
)
from ._charset import decode_strictly
from ._headers import clean, decode_words
from ._redact import hide_passwords
from ._scan import ReadRefused

MAX_SAVED_FILES = 50
#: Characters of a mail's text that are shown; the filter sees more, HTML more still.
MAX_SHOWN = 50_000
_MAX_FILTERED = 4 * MAX_SHOWN
_MAX_HTML = 2_000_000
CUT = f"[the text is cut here: only the first {MAX_SHOWN} characters are shown]"
DAMAGED = "[the HTML of this mail is damaged; a part of its text may be missing]"
UNREADABLE = (
    "[text not shown: its character set or encoding is unknown or not kept to, "
    "so a password in it could not be recognised]"
)
_ENCODINGS = ("", "7bit", "8bit", "binary", "quoted-printable", "base64")


class _Html(html.parser.HTMLParser):
    """HTML as text, with lines, paragraphs, cells and tables told apart.

    A data table is one paragraph, so a head cell "Password" hides all of it,
    wherever its value stands. A table with a single cell or another table in it
    only lays out the page; its paragraphs stay apart.
    """

    _LINES = ("br", "div", "li", "tr", "blockquote")
    _BLOCKS = ("p", "ul", "ol", "dl", "hr", "h1", "h2", "h3", "h4", "h5", "h6")

    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0
        self.tables = []  # [index of the first part, cells, holds a table]

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in self._LINES:
            self.parts.append("\n")
        elif tag in self._BLOCKS:
            self.parts.append("\n\n")
        elif tag in ("td", "th"):
            self.parts.append(" ")
            if self.tables:
                self.tables[-1][1] += 1
        elif tag == "table":
            if self.tables:
                self.tables[-1][2] = True
            self.tables.append([len(self.parts), 0, False])

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        elif tag in self._BLOCKS:
            self.parts.append("\n\n")
        elif tag == "table" and self.tables:
            self._end_table()

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

    def _end_table(self):
        start, cells, holds_table = self.tables.pop()
        if cells > 1 and not holds_table:
            text = "".join(self.parts[start:])
            rows = [line for line in re.split(r"[\r\n]+", text) if line.strip()]
            self.parts[start:] = ["\n".join(rows)]
        self.parts.insert(start, "\n\n")
        self.parts.append("\n\n")

    def text(self) -> str:
        while self.tables:
            self._end_table()
        lines = "".join(self.parts).replace("\r\n", "\n").split("\n")
        kept = [
            line
            for number, line in enumerate(lines)
            if line.strip() or (number and lines[number - 1].strip())
        ]
        return "\n".join(kept)


def _html_text(source: str) -> tuple[str, bool]:
    """(text, whether a part of it may be missing)."""
    parser = _Html()
    parser.feed(source)
    rest = parser.rawdata
    parser.close()
    open_comment = source.rfind("<!--") > source.rfind("-->")
    return parser.text(), bool(parser.skip or rest.strip() or open_comment)


@dataclass(frozen=True)
class ReceivedFile:
    """One attachment: ``filename`` is already safe, ``data`` never looked into."""

    filename: str
    content_type: str
    data: bytes = field(repr=False)

    @property
    def size(self) -> int:
        return len(self.data)


def parse_message(raw: bytes):
    return email.message_from_bytes(raw, policy=email.policy.default)


def _body_part(message):
    try:
        return message.get_body(preferencelist=("plain", "html"))
    except (AttributeError, KeyError, ValueError):
        return None


def _part_text(part) -> str | None:
    """The part's text, or None when it cannot be decoded for certain."""
    if str(part.get("content-transfer-encoding", "")).strip().lower() not in _ENCODINGS:
        return None
    try:
        data = part.get_payload(decode=True) or b""
        return decode_strictly(data, part.get_content_charset())
    except (LookupError, ValueError, TypeError, AttributeError):
        return None


def _other_versions(message, body) -> list[str]:
    """Kinds of the versions of the same text that are not the one shown."""
    return [
        clean(part.get_content_type(), single_line=True)[:80]
        for part, alternative in _leaves(message)
        if alternative and part is not body
    ]


def body_text(message) -> str:
    """The text, quotes included, cleaned; what may be a password is hidden.

    Whatever is left out is said in a line of its own.
    """
    part = _body_part(message)
    if part is None:
        return ""
    notes = [
        f"[not shown: this mail has another version of its text, {kind}]"
        for kind in _other_versions(message, part)
    ]
    text, damaged, cut = _part_text(part), False, False
    if text is None:
        return "\n".join([UNREADABLE, *notes])
    if part.get_content_subtype() == "html":
        cut = len(text) > _MAX_HTML
        text, damaged = _html_text(text[:_MAX_HTML])
    cut = cut or len(text) > _MAX_FILTERED
    text = hide_passwords(clean(text[:_MAX_FILTERED])).strip("\n")
    if damaged:
        notes.append(DAMAGED)
    if cut or len(text) > MAX_SHOWN:
        notes.append(CUT)
    return "\n".join([text[:MAX_SHOWN], *notes])


def _leaves(part, alternative: bool = False):
    """(part, lies in multipart/alternative) of each leaf; a forwarded mail is one."""
    if part.is_multipart() and part.get_content_maintype() == "multipart":
        inside = alternative or part.get_content_subtype() == "alternative"
        for child in part.iter_parts():
            yield from _leaves(child, inside)
    else:
        yield part, alternative


def _file_name(part) -> str:
    try:
        return decode_words(part.get_filename() or "")
    except (LookupError, ValueError, TypeError, AttributeError):
        return ""


def _data(part) -> bytes:
    if part.is_multipart():  # message/rfc822: the forwarded mail as it is
        inner = part.get_payload()
        return b"".join(block.as_bytes() for block in inner)
    return part.get_payload(decode=True) or b""


def received_files(message) -> list[ReceivedFile]:
    """Every part that is not the shown text, under a safe and unique name."""
    body, files, seen = _body_part(message), [], set()
    for part, alternative in _leaves(message):
        kind = clean(part.get_content_type(), single_line=True)
        name = _file_name(part)
        if part is body or (
            alternative and kind in ("text/plain", "text/html") and not name
        ):
            continue
        extension = os.path.splitext(re.split(r"[\\/]", name)[-1])[1].lower()
        if not name:
            extension = {"message/rfc822": ".eml", "text/plain": ".txt"}.get(kind, "")
        safe = sanitize_filename(name, "", extension)
        stem, extension = os.path.splitext(safe)
        counter = 2
        while safe.casefold() in seen:
            safe = f"{stem}-{counter}{extension}"
            counter += 1
        seen.add(safe.casefold())
        try:
            data = _data(part)
        except (LookupError, ValueError, TypeError, AttributeError):
            raise ReadRefused("an attachment cannot be decoded") from None
        files.append(ReceivedFile(safe, kind, data))
    return files


def _check_folder(path: Path) -> int:
    """An open descriptor of the user's own private folder ``path``."""
    try:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as exc:
        raise ReadRefused(f"the save folder cannot be used ({exc.strerror})") from None
    info = os.fstat(fd)
    if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o022:
        os.close(fd)
        raise ReadRefused("the save folder is not the user's own, or others can write")
    return fd


def save_files(
    files: list[ReceivedFile], save_to: Path, label: str
) -> tuple[Path, list[ReceivedFile], list[ReceivedFile]]:
    """Write ``files`` into a new 0700 folder below ``save_to`` (files 0600).

    Returns (folder, saved, left out). A file over the size limit of one
    attachment, or past the total or the count, is left out and named.
    """
    if not files:
        raise ReadRefused("the mail has no attachment")
    parent = _check_folder(save_to)
    try:
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        name = f"{label}-{stamp}"
        os.mkdir(name, 0o700, dir_fd=parent)
        folder = os.open(
            name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent
        )
    finally:
        os.close(parent)
    saved, left, total = [], [], 0
    try:
        os.fchmod(folder, 0o700)
        for item in files:
            if (
                item.size > MAX_ATTACHMENT_BYTES
                or total + item.size > MAX_TOTAL_ATTACHMENT_BYTES
                or len(saved) >= MAX_SAVED_FILES
            ):
                left.append(item)
                continue
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            with os.fdopen(
                os.open(item.filename, flags, 0o600, dir_fd=folder), "wb"
            ) as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(item.data)
            saved.append(item)
            total += item.size
    finally:
        os.close(folder)
    return save_to / name, saved, left


# EOF
