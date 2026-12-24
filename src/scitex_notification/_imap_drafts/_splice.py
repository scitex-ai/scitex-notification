#!/usr/bin/env python3
"""Replace the Cc header of a raw RFC 5322 message; every other byte stays.

The message is not parsed and written again: the header block is cut into
its fields as raw lines, the ``Cc`` fields are taken out, one new ``Cc``
field is put in, and the lines are joined. The blank line and everything
after it (the body, the MIME parts, the attachments) are the same bytes
object slice before and after.
"""

from __future__ import annotations

import email
import email.policy
import hashlib
import re
from email.utils import getaddresses
from typing import Sequence

from ._mailbox import DraftRefused
from ._message import _encode_mailbox

MAX_LINE = 76  # RFC 5322 2.1.1 recommends at most 78 with the line end
HARD_LINE = 998
SEND_LATER_PREFIX = b"x-send-later-"
# RFC 5322 2.2: a field name is printable ASCII without the colon.
_FIELD_NAME = re.compile(rb"([\x21-\x39\x3b-\x7e]+)[ \t]*:")


def split_message(raw: bytes) -> tuple[bytes, bytes]:
    """``(header block, blank line + body)``; refused without a blank line."""
    position = 0
    while position < len(raw):
        end = raw.find(b"\n", position)
        if end == -1:
            break
        if raw[position : end + 1] in (b"\r\n", b"\n"):
            return raw[:position], raw[position:]
        position = end + 1
    raise DraftRefused("the message has no blank line after its header")


def header_fields(header: bytes) -> list[bytes]:
    """The header block as raw fields: each with its folded lines and line ends."""
    fields: list[bytes] = []
    position = 0
    while position < len(header):
        end = header.find(b"\n", position)
        end = len(header) if end == -1 else end + 1
        line = header[position:end]
        if line[:1] in (b" ", b"\t") and fields:
            fields[-1] += line
        else:
            fields.append(line)
        position = end
    return fields


def field_name(field: bytes) -> bytes:
    """Lower-case name of a raw field; ``b""`` when the line is not a field."""
    match = _FIELD_NAME.match(field)
    return match.group(1).lower() if match else b""


def send_later_fields(raw: bytes) -> list[bytes]:
    """The raw ``X-Send-Later-*`` fields of a message, in order."""
    header, _rest = split_message(raw)
    return [
        field
        for field in header_fields(header)
        if field_name(field).startswith(SEND_LATER_PREFIX)
    ]


def body_sha256(raw: bytes) -> str:
    """SHA-256 of the blank line and everything after it."""
    return hashlib.sha256(split_message(raw)[1]).hexdigest()


def _fold_cc(pairs: Sequence, eol: bytes) -> bytes:
    """One ``Cc`` field, folded between mailboxes, ending with ``eol``."""
    lines, current = [], "Cc:"
    for index, (name, address) in enumerate(pairs):
        mailbox = _encode_mailbox(name, address)
        if index < len(pairs) - 1:
            mailbox += ","
        if current != "Cc:" and len(current) + 1 + len(mailbox) > MAX_LINE:
            lines.append(current)
            current = " " + mailbox
        else:
            current += " " + mailbox
    lines.append(current)
    if any(len(line) > HARD_LINE for line in lines):
        raise DraftRefused("cc has a recipient too long for one header line")
    try:
        return eol.join(line.encode("ascii") for line in lines) + eol
    except UnicodeEncodeError:
        raise DraftRefused("cc cannot be written as an ASCII header") from None


def _cc_addresses(header: bytes) -> list[str]:
    parsed = email.message_from_bytes(header + b"\r\n", policy=email.policy.compat32)
    values = [str(value) for value in parsed.get_all("Cc", [])]
    return [address for _name, address in getaddresses(values)]


def splice_cc(raw: bytes, pairs: Sequence) -> bytes:
    """``raw`` with its Cc header set to ``pairs``; nothing else changes.

    ``pairs`` are validated ``(display name, addr-spec)`` pairs
    (:func:`parse_recipients`). Existing ``Cc`` fields are removed and one
    new field takes the place of the first of them; without one it goes
    after ``To``, else at the end of the header. The result is checked
    before it is returned, and refused (DraftRefused) unless:

    * the blank line and the body are the same bytes;
    * every other header field is the same bytes, in the same order;
    * the ``X-Send-Later-*`` fields are the same bytes (none added, none
      changed, none removed);
    * the new header parses back to exactly the validated addresses.
    """
    if not pairs:
        raise DraftRefused("cc names no recipient")
    header, rest = split_message(raw)
    fields = header_fields(header)
    if not fields or any(not field.endswith(b"\n") for field in fields):
        raise DraftRefused("the header block is not made of whole lines")
    if any(not field_name(field) for field in fields):
        raise DraftRefused("the header block has a line that is not a header field")
    eol = b"\r\n" if fields[0].endswith(b"\r\n") else b"\n"
    kept = [field for field in fields if field_name(field) != b"cc"]
    names = [field_name(field) for field in fields]
    if b"cc" in names:
        position = names.index(b"cc")  # no Cc field comes before the first
    elif b"to" in names:
        position = len(names) - names[::-1].index(b"to")
    else:
        position = len(kept)
    new_fields = kept[:position] + [_fold_cc(pairs, eol)] + kept[position:]
    result = b"".join(new_fields) + rest

    new_header, new_rest = split_message(result)
    again = header_fields(new_header)
    if new_rest != rest:
        raise DraftRefused("the body would change; nothing is written")
    if [f for f in again if field_name(f) != b"cc"] != kept or len(again) != len(
        kept
    ) + 1:
        raise DraftRefused("another header would change; nothing is written")
    if send_later_fields(result) != send_later_fields(raw):
        raise DraftRefused("a Send Later header would change; nothing is written")
    if _cc_addresses(new_header) != [address for _name, address in pairs]:
        raise DraftRefused("cc cannot be written as a valid address header")
    return result


# EOF
