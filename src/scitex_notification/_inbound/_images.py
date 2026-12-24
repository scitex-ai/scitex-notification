#!/usr/bin/env python3
"""Every image a received message carries, however the mail app packed it.

Mail apps put a picture in a message in different ways:

* an attachment (``Content-Disposition: attachment``);
* an inline part, with ``Content-Disposition: inline`` or none at all,
  usually inside ``multipart/related`` and shown by the HTML part through
  ``<img src="cid:...">`` (Apple Mail, iPhone Mail, Thunderbird, Gmail);
* a part mislabelled ``application/octet-stream`` whose bytes are an image;
* HEIC/HEIF from an iPhone camera;
* a remote ``<img src="https://...">`` (a picture pasted from a web page),
  where the plain-text part shows only "View image".

:func:`extract_message_images` finds all of them. The type always comes from
the bytes; size and count limits apply to every kind. HEIC/HEIF is converted
to PNG when ``pillow-heif`` is installed, otherwise kept as is. Remote images
are fetched only when the caller passes ``fetch_remote`` (decide trust first).
Nothing is written, opened in a viewer or executed here.
"""

from __future__ import annotations

import hashlib
import html.parser
import re
from dataclasses import dataclass, field
from typing import Callable, Optional

from ._remote import RemoteImageRefused
from ._sniff import describe_content, heic_to_png, sniff_image

MAX_IMAGE_BYTES = 15 * 1024 * 1024  # each, decoded
MAX_IMAGES = 8  # per message
_IMAGE_NAME = re.compile(r"\.(png|jpe?g|gif|webp|heic|heif)$", re.I)


@dataclass(frozen=True)
class MessageImage:
    """One image of a message. ``origin``: attachment, inline, cid or remote."""

    content_type: str
    filename: str
    data: bytes = field(repr=False)
    origin: str
    source: str = ""  # Content-ID, or the remote host
    converted_from: Optional[str] = None


class _ImageRefs(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.sources: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            src = dict(attrs).get("src") or ""
            if src and src not in self.sources:
                self.sources.append(src.strip())


def _html_image_sources(message) -> list[str]:
    sources: list[str] = []
    for part in message.walk():
        if part.get_content_type() != "text/html" or part.is_multipart():
            continue
        try:
            text = part.get_content()
        except (LookupError, ValueError):
            text = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
        parser = _ImageRefs()
        parser.feed(text)
        sources += [s for s in parser.sources if s not in sources]
    return sources


def _cid(value) -> str:
    return str(value or "").strip().strip("<>").strip()


def _is_candidate(part) -> bool:
    content_type = part.get_content_type()
    if content_type.startswith("image/"):
        return True
    name = part.get_filename() or ""
    if part.get_content_disposition() == "attachment":
        return True
    return content_type == "application/octet-stream" and bool(_IMAGE_NAME.search(name))


class _Collector:
    def __init__(self, max_bytes, max_count):
        self.max_bytes, self.max_count = max_bytes, max_count
        self.images: list[MessageImage] = []
        self.skipped: list[str] = []
        self.digests: set[str] = set()

    def add(self, data, label, filename, origin, source=""):
        kind = sniff_image(data) if data else None
        if not data:
            self.skipped.append(f"{label}: empty or undecodable")
        elif len(data) > self.max_bytes:
            self.skipped.append(f"{label}: {len(data)} bytes, over {self.max_bytes}")
        elif kind is None:
            self.skipped.append(
                f"{label}: content is {describe_content(data)}, not an allowed image"
            )
        elif hashlib.sha256(data).hexdigest() in self.digests:
            self.skipped.append(f"{label}: same picture as an earlier image")
        elif len(self.images) >= self.max_count:
            self.skipped.append(f"{label}: over {self.max_count} images per message")
        else:
            self.digests.add(hashlib.sha256(data).hexdigest())
            converted = None
            if kind in ("image/heic", "image/heif"):
                png = heic_to_png(data)
                if png is not None:
                    converted, kind, data = kind, "image/png", png
            self.images.append(
                MessageImage(kind, filename, data, origin, source, converted)
            )


def extract_message_images(
    message,
    *,
    max_bytes: int = MAX_IMAGE_BYTES,
    max_count: int = MAX_IMAGES,
    fetch_remote: Optional[Callable[[str, int], bytes]] = None,
) -> tuple[list[MessageImage], list[str]]:
    """(images, skipped reasons) of a parsed ``email.message.EmailMessage``.

    ``fetch_remote(url, max_bytes)`` is called for each ``https`` image the
    HTML references (e.g. :func:`fetch_remote_image`); without it those are
    listed as skipped with their host. ``cid:`` references are matched to the
    inline parts that carry them, so each picture is returned once.
    """
    collector = _Collector(max_bytes, max_count)
    sources = _html_image_sources(message)
    referenced = {_cid(s[4:]) for s in sources if s.lower().startswith("cid:")}
    for part in message.walk():
        if part.is_multipart() or not _is_candidate(part):
            continue
        cid = _cid(part.get("Content-ID"))
        disposition = part.get_content_disposition()
        origin = (
            "cid"
            if cid and cid in referenced
            else ("attachment" if disposition == "attachment" else "inline")
        )
        name = str(part.get_filename() or "")
        label = f"{name or '(no name)'} ({part.get_content_type()}, {origin})"
        try:
            data = part.get_payload(decode=True) or b""
        except (LookupError, ValueError):
            data = b""
        collector.add(data, label[:120], name, origin, cid)
    for src in sources:
        if not src.lower().startswith(("http://", "https://")):
            continue
        host = re.sub(r"^https?://([^/?#]+).*$", r"\1", src, flags=re.I)
        label = f"remote image from {host}"
        if fetch_remote is None:
            collector.skipped.append(f"{label}: not fetched")
            continue
        try:
            data = fetch_remote(src, max_bytes)
        except RemoteImageRefused as exc:
            collector.skipped.append(f"{label}: {exc}")
            continue
        tail = src.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
        collector.add(data, label, tail, "remote", host)
    return collector.images, collector.skipped


# EOF
