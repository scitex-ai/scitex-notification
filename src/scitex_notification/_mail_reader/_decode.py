#!/usr/bin/env python3
"""Charset-tolerant decoding of headers and text; Japanese mail included."""

from __future__ import annotations

import datetime as dt
import email
import email.header
import email.policy
import email.utils
import re

# Charsets labelled one way but written with a superset (Japanese mail, mostly).
_CHARSET_SUPERSET = {
    "shift_jis": "cp932",
    "shift-jis": "cp932",
    "sjis": "cp932",
    "x-sjis": "cp932",
    "ms_kanji": "cp932",
    "windows-31j": "cp932",
    "iso-2022-jp": "iso2022_jp_ext",
    "iso2022-jp": "iso2022_jp_ext",
    "csiso2022jp": "iso2022_jp_ext",
    "euc-jp": "euc_jis_2004",
    "gb2312": "gb18030",
    "gbk": "gb18030",
    "ks_c_5601-1987": "cp949",
    "euc-kr": "cp949",
    "us-ascii": "utf-8",
    "ascii": "utf-8",
}


def decode_bytes(raw: bytes, charset: str | None) -> str:
    """Bytes -> text: declared charset, its superset, ISO-2022-JP, UTF-8, CP932.

    7-bit ISO-2022-JP also "decodes" as UTF-8 (escape sequences and all), so
    bytes carrying a JIS escape are converted before UTF-8 is tried.
    """
    declared = (charset or "").strip().strip('"').lower()
    for name in (declared, _CHARSET_SUPERSET.get(declared)):
        if not name:
            continue
        try:
            return raw.decode(name)
        except (LookupError, UnicodeDecodeError):
            continue
    if b"\x1b$" in raw:  # ISO-2022-JP with vendor characters (CP50220-style)
        return iso2022jp_to_text(raw)
    for name in ("utf-8", "cp932"):
        try:
            return raw.decode(name)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


_ESCAPES = {
    b"(B": "ascii",
    b"(J": "ascii",
    b"(I": "kana",
    b"$@": "kanji",
    b"$B": "kanji",
}


def _jis_pair_to_sjis(j1: int, j2: int) -> bytes:
    s1 = ((j1 + 1) >> 1) + (0x70 if j1 <= 0x5E else 0xB0)
    s2 = j2 + 0x1F + (1 if j2 >= 0x60 else 0) if j1 % 2 else j2 + 0x7E
    return bytes((s1 & 0xFF, s2 & 0xFF))


def iso2022jp_to_text(raw: bytes) -> str:
    """ISO-2022-JP bytes -> text via Shift_JIS / CP932.

    Windows mail clients write NEC and IBM extension characters (①, ㈱, Ⅲ)
    into ISO-2022-JP; Python's strict codecs reject them. Each JIS
    double-byte pair is mapped to its Shift_JIS pair and the result is
    decoded as CP932, which contains those extensions.
    """
    out = bytearray()
    mode, i = "ascii", 0
    while i < len(raw):
        b = raw[i]
        if b == 0x1B:
            two = bytes(raw[i + 1 : i + 3])
            if two in _ESCAPES:
                mode, i = _ESCAPES[two], i + 3
                continue
            if two == b"$(" and i + 3 < len(raw):  # ESC $ ( Q / O / D
                mode, i = "kanji", i + 4
                continue
        if mode == "kanji" and 0x21 <= b <= 0x7E and i + 1 < len(raw):
            out += _jis_pair_to_sjis(b, raw[i + 1])
            i += 2
            continue
        out.append(b + 0x80 if mode == "kana" and 0x21 <= b <= 0x5F else b)
        i += 1
    return bytes(out).decode("cp932", errors="replace")


def decode_header_text(value) -> str:
    """RFC 2047 encoded-words (any charset) -> one line of text."""
    text = str(value or "")
    if "=?" not in text:
        return re.sub(r"\s+", " ", text).strip()
    out = []
    try:
        pieces = email.header.decode_header(text)
    except Exception:  # malformed header is data, not an error
        return re.sub(r"\s+", " ", text).strip()
    for chunk, charset in pieces:
        out.append(decode_bytes(chunk, charset) if isinstance(chunk, bytes) else chunk)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def _raw_header(msg, name: str) -> list[str]:
    try:
        values = msg.get_all(name) or []
    except Exception:
        return []
    return [str(v) for v in values]


def addresses(msg, name: str) -> list[dict]:
    """[{name, address}] with display names decoded; addresses lower-cased."""
    values = [decode_header_text(v) for v in _raw_header(msg, name)]
    out = []
    for display, address in email.utils.getaddresses(values):
        if address or display:
            out.append({"name": display.strip(), "address": address.strip().lower()})
    return out[:50]


def to_iso(date_header: str) -> str:
    try:
        parsed = email.utils.parsedate_to_datetime(date_header)
    except (TypeError, ValueError, IndexError):
        return ""
    if parsed is None:
        return ""
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc).isoformat()


HEADER_FIELDS = (
    "DATE",
    "FROM",
    "TO",
    "CC",
    "SUBJECT",
    "MESSAGE-ID",
    "IN-REPLY-TO",
    "REFERENCES",
    "X-SCITEX-DRAFT-ID",
)


def parse_headers(raw: bytes) -> dict:
    """A header block (bytes) -> the summary fields agents need."""
    msg = email.message_from_bytes(raw or b"", policy=email.policy.compat32)

    def one(name):
        values = _raw_header(msg, name)
        return decode_header_text(values[0]) if values else ""

    date_raw = one("Date")
    return {
        "date": to_iso(date_raw),
        "date_header": date_raw,
        "from": addresses(msg, "From"),
        "to": addresses(msg, "To"),
        "cc": addresses(msg, "Cc"),
        "subject": one("Subject"),
        "message_id": one("Message-ID"),
        "in_reply_to": one("In-Reply-To"),
        "references": one("References"),
        "draft_id": one("X-SciTeX-Draft-Id"),
    }


# EOF
