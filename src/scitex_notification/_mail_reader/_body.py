#!/usr/bin/env python3
"""Message bodies and attachments from a parsed message. Content is untrusted data."""

from __future__ import annotations

import email
import email.policy
import email.utils
import html
import re
from html.parser import HTMLParser

from ._decode import decode_bytes, decode_header_text



class _TextExtractor(HTMLParser):
    _BLOCK = {
        "p",
        "div",
        "br",
        "tr",
        "li",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "table",
        "blockquote",
        "pre",
        "hr",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head", "title"):
            self._skip += 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head", "title"):
            self._skip = max(0, self._skip - 1)
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(markup)
        parser.close()
    except Exception:  # broken markup is data: fall back to tag stripping
        return html.unescape(re.sub(r"<[^>]+>", " ", markup))
    text = "".join(parser.parts).replace("\xa0", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def part_text(part) -> str:
    payload = part.get_payload(decode=True)
    if payload is None:
        payload = str(part.get_payload() or "").encode("utf-8", "replace")
    return decode_bytes(payload, part.get_content_charset())


def part_filename(part) -> str:
    name = part.get_filename() or part.get_param("name") or ""
    if isinstance(name, tuple):  # RFC 2231 triple
        name = email.utils.collapse_rfc2231_value(name)
    return decode_header_text(name)


def _disposition(part) -> str:
    value = part.get("Content-Disposition", "")
    return str(value).split(";", 1)[0].strip().lower()


def walk_message(msg):
    """Return (text body, source type, attachments) for a parsed message.

    Body: first ``text/plain`` that is not an attachment, else the first
    ``text/html`` converted to text. Attachments: every leaf part with
    ``Content-Disposition: attachment`` or a filename (inline images
    included); an attached ``message/rfc822`` is one ``.eml`` attachment.
    Each attachment is ``(meta dict, part)``.
    """
    plain, html_part = None, None
    attachments: list[tuple[dict, object]] = []

    def visit(part):
        nonlocal plain, html_part
        ctype = part.get_content_type()
        disp = _disposition(part)
        if ctype == "message/rfc822" and disp == "attachment":
            attachments.append(
                (
                    {
                        "filename": part_filename(part) or "message.eml",
                        "content_type": ctype,
                    },
                    part,
                )
            )
            return
        if part.is_multipart():
            for child in part.get_payload() or []:
                visit(child)
            return
        name = part_filename(part)
        if disp == "attachment" or (
            name and not (ctype == "text/plain" and disp != "attachment")
        ):
            attachments.append(({"filename": name, "content_type": ctype}, part))
            return
        if ctype == "text/plain" and plain is None:
            plain = part
        elif ctype == "text/html" and html_part is None:
            html_part = part

    visit(msg)
    if plain is not None:
        text, source = part_text(plain), "text/plain"
    elif html_part is not None:
        text, source = html_to_text(part_text(html_part)), "text/html"
    else:
        text, source = "", ""
    return text.replace("\r\n", "\n"), source, attachments


def attachment_bytes(part) -> bytes:
    if part.get_content_type() == "message/rfc822":
        inner = part.get_payload()
        if isinstance(inner, list) and inner:
            return inner[0].as_bytes()
        return part.get_payload(decode=True) or b""
    return part.get_payload(decode=True) or b""


def parse_message(raw: bytes):
    return email.message_from_bytes(raw, policy=email.policy.compat32)


# EOF
