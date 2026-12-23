#!/usr/bin/env python3
# File: src/scitex_notification/_attachments.py

"""Checked email attachments: images shown inline, PDFs attached.

An :class:`Attachment` is built only through :func:`make_attachment` (bytes
in memory) or :func:`load_attachment` (a regular file). Both enforce the same
rules, so a message can never carry an unchecked file:

* any file type may be attached; for PNG, JPEG, WebP and PDF the type is
  sniffed from the bytes and must match the file extension (images are shown
  inline, everything else is attached with a type guessed from its extension);
* each file is at most :data:`MAX_ATTACHMENT_BYTES` (10 MiB) and not empty;
* the filename is sanitised to a basename of letters/digits of any script
  and ``._-`` keeping its (lower-cased) extension (non-ASCII
  names travel RFC 2231-encoded in the MIME headers).

:func:`check_attachments` adds the per-message limits (at most
:data:`MAX_ATTACHMENTS` files, :data:`MAX_TOTAL_ATTACHMENT_BYTES` in total)
and makes the names unique; ``send_email(attachments=...)`` always calls it.
"""

from __future__ import annotations

import html as _html
import mimetypes
import os
import re
import stat
import unicodedata
from dataclasses import dataclass, field
from email.utils import make_msgid
from pathlib import Path
from typing import Iterable, Optional, Union

MiB = 1024 * 1024
MAX_ATTACHMENTS = 8
MAX_ATTACHMENT_BYTES = 10 * MiB
MAX_TOTAL_ATTACHMENT_BYTES = 20 * MiB
_NAME_STEM_MAX = 60

# extension -> MIME type; the extension must agree with the sniffed bytes.
_EXTENSIONS = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}
_CANONICAL_EXTENSION = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
}
INLINE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})
_GENERIC_TYPE = "application/octet-stream"
_EXTENSION_RE = re.compile(r"\.[a-z0-9]{1,10}")


class AttachmentError(ValueError):
    """One or more attachments break the rules; ``violations`` lists each."""

    def __init__(self, violations: Iterable[str]):
        self.violations = list(violations)
        lines = "\n".join(f"  - {v}" for v in self.violations)
        super().__init__(f"attachments rejected:\n{lines}")


@dataclass(frozen=True)
class Attachment:
    """A checked attachment. Build it with :func:`make_attachment`."""

    filename: str
    content_type: str
    data: bytes = field(repr=False)
    content_id: str = ""

    @property
    def inline(self) -> bool:
        """Images are shown inside the HTML part; everything else is attached."""
        return self.content_type in INLINE_TYPES

    @property
    def size(self) -> int:
        return len(self.data)


def sniff_type(data: bytes) -> Optional[str]:
    """MIME type from the leading bytes, or ``None`` for an unsupported type."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    return None


#: Office files. ``mimetypes`` knows them only where the system has a list of its
#: own (``/etc/mime.types``); without one a sheet arrived as an unknown file.
OFFICE_TYPES = {
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".odp": "application/vnd.oasis.opendocument.presentation",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def guess_type(extension: str) -> str:
    """MIME type for an extension outside the sniffed set (never inline)."""
    extension = extension.lower()
    guessed = OFFICE_TYPES.get(extension) or mimetypes.guess_type("x" + extension)[0]
    if not guessed or guessed in INLINE_TYPES or guessed == "application/pdf":
        return _GENERIC_TYPE
    return guessed


def sanitize_filename(name: str, content_type: str, extension: str = "") -> str:
    """Safe basename of letters, digits and ``._-`` with the canonical extension.

    Letters and digits of any script are kept (``研究資金.pdf`` stays readable;
    the MIME headers carry it RFC 2231-encoded). Directory parts, control and
    bidi characters, quotes, spaces and other symbols are replaced, so the name
    is safe in a MIME header and on any file system the recipient saves to.
    """
    base = re.split(r"[\\/]", str(name))[-1]
    stem = base.rsplit(".", 1)[0] if "." in base else base
    # Control and format characters (CR/LF, bidi overrides) become separators,
    # so "rtl‮gnp" cannot read as a different name.
    stem = "".join("_" if unicodedata.category(c)[0] == "C" else c for c in stem)
    stem = unicodedata.normalize("NFKC", stem)
    stem = "".join(
        c if c in "._-" or unicodedata.category(c)[0] in "LN" else "_" for c in stem
    )
    stem = re.sub(r"_{2,}", "_", stem).strip("._-")[:_NAME_STEM_MAX].strip("._-")
    suffix = _CANONICAL_EXTENSION.get(content_type) or (
        extension if _EXTENSION_RE.fullmatch(extension) else ""
    )
    return (stem or "attachment") + suffix


_CONTENT_ID = re.compile(r"[A-Za-z0-9._%+-]{1,128}@[A-Za-z0-9.-]{1,128}")


def _content_id() -> str:
    return make_msgid(idstring="att", domain="scitex.ai")[1:-1]


def make_attachment(
    filename: str, data: bytes, content_id: Optional[str] = None
) -> Attachment:
    """Check ``data`` under ``filename`` and return an :class:`Attachment`.

    ``content_id`` (``local@domain``, no angle brackets) lets an HTML body
    reference the image as ``cid:<content_id>``; omitted, one is generated.
    Raises :class:`AttachmentError` when the bytes are empty, too large, of
    an unsupported type, or of a type the extension does not name.
    """
    label = str(filename)
    if not isinstance(data, (bytes, bytearray)):
        raise AttachmentError([f"{label}: data must be bytes"])
    data = bytes(data)
    violations = []
    extension = os.path.splitext(re.split(r"[\\/]", label)[-1])[1].lower()
    declared = _EXTENSIONS.get(extension)
    sniffed = sniff_type(data)
    if not data:
        violations.append(f"{label}: file is empty")
    elif len(data) > MAX_ATTACHMENT_BYTES:
        violations.append(
            f"{label}: {len(data)} bytes exceeds the {MAX_ATTACHMENT_BYTES} byte limit"
        )
    if declared is None:
        # Any other type is attached as-is (Excel, Word, zip, …); it is never
        # shown inline, so its bytes cannot pose as an image or PDF.
        content_type = guess_type(extension)
    elif data and sniffed != declared:
        violations.append(
            f"{label}: content is {sniffed or 'not a supported type'}, "
            f"but the extension says {declared}"
        )
    if content_id is not None and not _CONTENT_ID.fullmatch(content_id):
        violations.append(f"{label}: content_id must look like local@domain")
    if violations:
        raise AttachmentError(violations)
    if declared is not None:
        content_type = sniffed
    return Attachment(
        sanitize_filename(label, content_type, extension),
        content_type,
        data,
        content_id or _content_id(),
    )


def load_attachment(path: Union[str, Path]) -> Attachment:
    """Read a regular file (never following a final symlink) and check it.

    The size is checked on the open descriptor before reading, so an
    oversized file is refused without being loaded.
    """
    path = Path(path)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise AttachmentError([f"{path}: cannot open ({exc.strerror})"]) from None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise AttachmentError([f"{path}: not a regular file"])
        if info.st_size > MAX_ATTACHMENT_BYTES:
            raise AttachmentError(
                [
                    f"{path}: {info.st_size} bytes exceeds the "
                    f"{MAX_ATTACHMENT_BYTES} byte limit"
                ]
            )
        data = stream.read(MAX_ATTACHMENT_BYTES + 1)
    return make_attachment(path.name, data)


def check_attachments(
    attachments: Iterable[Union[Attachment, str, Path]],
) -> list[Attachment]:
    """Load paths, enforce the per-message limits, and make names unique.

    Every problem is collected before raising :class:`AttachmentError`, so a
    caller can fix them all at once.
    """
    items = list(attachments)
    violations = []
    if len(items) > MAX_ATTACHMENTS:
        violations.append(
            f"{len(items)} attachments exceeds the limit of {MAX_ATTACHMENTS}"
        )
    checked = []
    for item in items:
        try:
            if isinstance(item, Attachment):
                # Re-check: a hand-built Attachment must obey the same rules.
                checked.append(
                    make_attachment(item.filename, item.data, item.content_id or None)
                )
            elif isinstance(item, (str, Path)):
                checked.append(load_attachment(item))
            else:
                violations.append(f"unsupported attachment value {type(item).__name__}")
        except AttachmentError as exc:
            violations.extend(exc.violations)
    total = sum(a.size for a in checked)
    if total > MAX_TOTAL_ATTACHMENT_BYTES:
        violations.append(
            f"{total} bytes in total exceeds the {MAX_TOTAL_ATTACHMENT_BYTES} byte limit"
        )
    if violations:
        raise AttachmentError(violations)
    seen = set()
    unique = []
    for attachment in checked:
        name = attachment.filename
        stem, extension = os.path.splitext(name)
        counter = 2
        while name.lower() in seen:
            name = f"{stem}-{counter}{extension}"
            counter += 1
        seen.add(name.lower())
        unique.append(
            Attachment(
                name, attachment.content_type, attachment.data, attachment.content_id
            )
        )
    return unique


def images_html(attachments: Iterable[Attachment]) -> str:
    """HTML block showing each inline image by ``cid:`` reference."""
    figures = [
        '<figure style="margin: 0.8em 0;">'
        f'<img src="cid:{_html.escape(a.content_id, quote=True)}" '
        f'alt="{_html.escape(a.filename, quote=True)}" '
        'style="max-width: 100%; height: auto; display: block;">'
        f'<figcaption style="color: #666; font-size: 12px;">'
        f"{_html.escape(a.filename)}</figcaption></figure>"
        for a in attachments
        if a.inline
    ]
    return "\n".join(figures)


def embed_images(html_body: str, attachments: Iterable[Attachment]) -> str:
    """Insert the inline images before ``</body>`` (or append them).

    Images the HTML already references by ``cid:`` are left where they are.
    """
    pending = [
        a for a in attachments if a.inline and f"cid:{a.content_id}" not in html_body
    ]
    block = images_html(pending)
    if not block:
        return html_body
    marker = re.search(r"</body\s*>", html_body, flags=re.IGNORECASE)
    if marker is None:
        return html_body + block + "\n"
    return html_body[: marker.start()] + block + "\n" + html_body[marker.start() :]


# EOF
