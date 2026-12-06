#!/usr/bin/env python3
"""Build an RFC 5322 draft with the package's MIME builder and a draft-id header."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from email.header import Header, decode_header, make_header
from email.utils import formataddr, formatdate, getaddresses, make_msgid
from typing import Optional, Sequence, Union

from .._backends._email import _build_message
from ._mailbox import DraftRefused

DRAFT_ID_HEADER = "X-SciTeX-Draft-Id"
_DRAFT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
_ADDRESS = re.compile(r"[^@\s<>,;\"]+@[^@\s<>,;\"]+\.[^@\s<>,;\"]+")
# A recipient's addr-spec: printable ASCII only, so the header never needs an
# encoded-word around the address itself.
_RECIPIENT = re.compile(
    r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"
)
MAX_RECIPIENTS = 50


@dataclass(frozen=True)
class Draft:
    """A built draft: the bytes to APPEND and the IDs that identify it."""

    raw: bytes
    draft_id: str
    message_id: str
    to: str
    subject: str
    cc: str = ""


def check_draft_id(draft_id: str) -> str:
    if not _DRAFT_ID.fullmatch(str(draft_id or "")):
        raise DraftRefused(
            "draft id must be 1-128 characters of letters, digits and . _ : - "
            "(starting with a letter or digit)"
        )
    return str(draft_id)


def _check_line(label: str, value: str) -> str:
    if value is None or any(c in str(value) for c in "\r\n\0"):
        raise DraftRefused(f"{label} must be a single line")
    return str(value)


def _is_ascii(text: str) -> bool:
    try:
        text.encode("ascii")
    except UnicodeEncodeError:
        return False
    return True


def _has_control(text: str) -> bool:
    return any(ord(c) < 32 or ord(c) == 127 for c in text)


def _decoded_name(name: str) -> str:
    """``name`` as a mail reader shows it: RFC 2047 encoded-words decoded."""
    try:
        return str(make_header(decode_header(name)))
    except (ValueError, LookupError, UnicodeError):
        return name


def parse_recipients(value: Union[str, Sequence[str]], label: str = "to") -> list:
    """``(display name, addr-spec)`` pairs of one To or Cc option.

    ``value`` is one string or several; each may hold several recipients
    separated by commas, written ``addr@host`` or ``Name <addr@host>``.
    Anything else is refused (DraftRefused): no recipient at all, a
    recipient without a valid ASCII addr-spec, or a control character.
    A display name with a comma must be quoted (``"Doe, Jane" <j@host>``).
    """
    values = [value] if isinstance(value, str) or value is None else list(value)
    pairs = []
    for text in values:
        text = _check_line(label, text).strip()
        if _has_control(text):
            raise DraftRefused(f"{label} must not contain control characters")
        if not text:
            raise DraftRefused(f"{label} names no recipient")
        found = getaddresses([text])
        if not found:
            raise DraftRefused(f"{label} names no recipient")
        for name, address in found:
            if not _RECIPIENT.fullmatch(address or ""):
                raise DraftRefused(
                    f"{label} has a recipient without a valid address: "
                    f"{(name or address or text)!r} (write addr@host or "
                    f"Name <addr@host>)"
                )
            if _has_control(_decoded_name(name)):  # an encoded line break
                raise DraftRefused(
                    f"{label} has a display name with control characters"
                )
            pairs.append((name.strip(), address))
    if len(pairs) > MAX_RECIPIENTS:
        raise DraftRefused(f"{label} names more than {MAX_RECIPIENTS} recipients")
    return pairs


def _encode_mailbox(name: str, address: str) -> str:
    """One RFC 5322 mailbox in ASCII; a non-ASCII name is RFC 2047 encoded."""
    if not name:
        return address
    if _is_ascii(name):
        return formataddr((name, address))  # quotes and escapes as needed
    # Encoded-words of at most 75 characters each, separated by one space.
    words = Header(name, "utf-8").encode().replace("\n", "")
    return f"{words} <{address}>"


def format_recipients(pairs: Sequence, label: str = "to") -> str:
    """The ASCII header value for ``pairs``, checked by parsing it back.

    The value is refused unless a parser reads exactly the addr-specs that
    were validated, in order: what is written is what was checked.
    """
    value = ", ".join(_encode_mailbox(name, address) for name, address in pairs)
    read_back = [address for _name, address in getaddresses([value])]
    if read_back != [address for _name, address in pairs]:
        raise DraftRefused(f"{label} cannot be written as a valid address header")
    return value


def show_recipients(pairs: Sequence) -> str:
    """``pairs`` as readable text (names not encoded), for the CLI summary."""
    return ", ".join(
        formataddr((name, address)) if _is_ascii(name) else f"{name} <{address}>"
        for name, address in pairs
    )


def check_recipients(to: Union[str, Sequence[str]], label: str = "to") -> str:
    """Validate recipients; return the RFC 5322/2047 header value (ASCII)."""
    return format_recipients(parse_recipients(to, label), label)


def build_draft(
    from_addr: str,
    to: Union[str, Sequence[str]],
    subject: str,
    body: str,
    attachments: Optional[Sequence] = None,
    in_reply_to: Optional[str] = None,
    references: Optional[Union[str, Sequence[str]]] = None,
    draft_id: Optional[str] = None,
    from_name: Optional[str] = None,
    html_body: Optional[str] = None,
    cc: Optional[Union[str, Sequence[str]]] = None,
) -> Draft:
    """Return a :class:`Draft` ready for :func:`put_draft`.

    The structure (plain text, optional HTML alternative, inline images,
    attached PDFs) comes from the same builder outgoing notices use, so
    Thunderbird and iPhone Mail show attachments the same way. The draft
    gets a fresh ``Message-ID`` on the sender's domain, a ``Date`` and a
    ``X-SciTeX-Draft-Id`` header (``draft_id``, or a random one) by which
    :func:`list_drafts` recognises drafts this tool placed.
    ``in_reply_to`` / ``references`` make it a reply in the parent's thread.

    ``to`` and ``cc`` take ``addr@host`` or ``Name <addr@host>``, several
    separated by commas or given as a list (:func:`parse_recipients`). Each
    becomes a real RFC 5322 mailbox; a non-ASCII display name is RFC 2047
    encoded on its own, never together with the address. ``cc`` adds a
    ``Cc`` header and nothing else: a draft is never sent by this tool.
    """
    sender = _check_line("from", from_addr).strip()
    if not _ADDRESS.fullmatch(sender):
        raise DraftRefused(f"from is not a plain address: {sender!r}")
    to_pairs = parse_recipients(to, "to")
    cc_pairs = parse_recipients(cc, "cc") if cc else []
    recipients = format_recipients(to_pairs, "to")
    copied = format_recipients(cc_pairs, "cc") if cc_pairs else ""
    subject = _check_line("subject", subject)
    draft_id = check_draft_id(draft_id or uuid.uuid4().hex)
    message_id = make_msgid(domain=sender.rsplit("@", 1)[1])
    try:
        message = _build_message(
            to=recipients,
            subject=subject,
            body=str(body),
            from_addr=sender,
            message_id=message_id,
            from_name=from_name,
            html_body=html_body,
            attachments=attachments,
            in_reply_to=in_reply_to,
            references=references,
        )
    except ValueError as exc:  # AttachmentError is a ValueError too
        raise DraftRefused(str(exc)) from None
    if copied:
        message["Cc"] = copied
    message["Date"] = formatdate(localtime=False, usegmt=True)
    message[DRAFT_ID_HEADER] = draft_id
    return Draft(
        raw=message.as_bytes(),
        draft_id=draft_id,
        message_id=message_id,
        to=show_recipients(to_pairs),
        subject=subject,
        cc=show_recipients(cc_pairs),
    )


# EOF
