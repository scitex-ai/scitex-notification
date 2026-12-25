#!/usr/bin/env python3
"""The text and the attachments of one message; nothing is ever opened or run."""

from __future__ import annotations

import datetime as dt
import email
import email.policy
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
from .._inbound._reply_body import _Text
from ._headers import clean, decode_words
from ._redact import hide_passwords
from ._scan import ReadRefused

MAX_SAVED_FILES = 50


class _Html(_Text):
    """As the inbox reader's, with table cells kept apart (label | value)."""

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if tag in ("td", "th"):
            self.parts.append(" ")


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


def _part_text(part) -> str:
    try:
        return part.get_content()
    except (LookupError, ValueError, AttributeError):
        return (part.get_payload(decode=True) or b"").decode("utf-8", "replace")


def body_text(message) -> str:
    """The whole text, quotes included, cleaned, lines with a password hidden."""
    part = _body_part(message)
    if part is None:
        return ""
    text = _part_text(part)
    if part.get_content_subtype() == "html":
        parser = _Html()
        parser.feed(text)
        text = "".join(parser.parts)
    return hide_passwords(clean(text)).strip("\n")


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
        return inner[0].as_bytes() if inner else b""
    return part.get_payload(decode=True) or b""


def received_files(message) -> list[ReceivedFile]:
    """Every part that is not the shown text, under a safe and unique name."""
    body, files, seen = _body_part(message), [], set()
    for part, alternative in _leaves(message):
        kind = clean(part.get_content_type(), single_line=True)
        name = _file_name(part)
        if part is body or (alternative and kind.startswith("text/") and not name):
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
