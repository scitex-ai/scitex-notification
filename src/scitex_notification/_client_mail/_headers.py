#!/usr/bin/env python3
"""Header fields of an untrusted message: unfolding, decoding, the one sender."""

from __future__ import annotations

import email
import email.errors
import email.header
import email.policy
import email.utils
import re
import unicodedata

ADDRESS = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9.-]{1,255}")
_FOLD = re.compile(r"\r?\n(?=[ \t])")
_MESSAGE_ID = re.compile(r"<[^<>\s]{1,998}>")
Fields = tuple[tuple[str, str], ...]


def read_fields(raw: bytes, wanted=None) -> Fields:
    """(lower-case name, unfolded value) of every header field, in order."""
    message = email.message_from_bytes(raw, policy=email.policy.compat32)
    found = []
    for name, value in message.raw_items():
        name = name.lower()
        if wanted is not None and name not in wanted:
            continue
        data = str(value).encode("utf-8", "surrogateescape")
        text = _FOLD.sub("", data.decode("utf-8", "replace"))
        found.append((name, re.sub(r"[\r\n]", " ", text).strip()))
    return tuple(found)


def values(fields: Fields, name: str) -> list[str]:
    return [value for key, value in fields if key == name]


def decode_words(text: str) -> str:
    """RFC 2047 encoded words -> text; a broken one never raises."""
    try:
        chunks = email.header.decode_header(text)
    except (email.errors.HeaderParseError, ValueError):
        return text
    parts = []
    for chunk, charset in chunks:
        if isinstance(chunk, bytes):
            try:
                chunk = chunk.decode(charset or "utf-8", "replace")
            except (LookupError, ValueError):
                chunk = chunk.decode("utf-8", "replace")
        parts.append(chunk)
    return "".join(parts)


def normalise_words(text: str) -> str:
    """For comparing subjects: NFKC, case folded, no spaces or invisible characters."""
    text = unicodedata.normalize("NFKC", text).casefold()
    text = unicodedata.normalize("NFKC", text)
    return "".join(
        c
        for c in text
        if not c.isspace() and unicodedata.category(c) not in ("Cc", "Cf")
    )


def clean(text: str, single_line: bool = False) -> str:
    """Printable text only: no control, bidi, zero-width or tag characters."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")
    text = re.sub("[\u2028\u2029\x0b\x0c\x85]", "\n", text)
    text = "".join(c for c in text if c == "\n" or unicodedata.category(c)[0] != "C")
    return " ".join(text.split()) if single_line else text


def single_sender(fields: Fields) -> str | None:
    """The one From address, or None (0 or 2+ fields or addresses, or unclear).

    Two independent parsers must agree, so ``a@client <b@attacker>`` or a
    quoted display name that looks like an address cannot pass for ``a``.
    """
    found = values(fields, "from")
    if len(found) != 1:
        return None
    try:
        pairs = email.utils.getaddresses([found[0]])
        parsed = email.policy.default.header_factory("From", found[0]).addresses
        others = [item.addr_spec for item in parsed]
    except Exception:  # any sender can write here; a parser fault is "no sender"
        return None
    if len(pairs) != 1 or len(others) != 1:
        return None
    address = pairs[0][1].strip().lower()
    if address != others[0].strip().lower() or not ADDRESS.fullmatch(address):
        return None
    return address


def subject_of(fields: Fields) -> str:
    """The decoded subject; empty when there is none or more than one."""
    found = values(fields, "subject")
    return decode_words(found[0]) if len(found) == 1 else ""


def message_id_of(fields: Fields) -> str:
    found = values(fields, "message-id")
    ids = _MESSAGE_ID.findall(found[0]) if len(found) == 1 else []
    return ids[0] if len(ids) == 1 else ""


def answered_ids(fields: Fields) -> set[str]:
    """Message-IDs named by In-Reply-To and References."""
    text = " ".join(values(fields, "in-reply-to") + values(fields, "references"))
    return set(_MESSAGE_ID.findall(text))


# EOF
