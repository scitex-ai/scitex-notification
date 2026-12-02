#!/usr/bin/env python3
"""Build an RFC 5322 draft with the package's MIME builder and a draft-id header."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from email.utils import formatdate, getaddresses, make_msgid
from typing import Optional, Sequence, Union

from .._backends._email import _build_message
from ._mailbox import DraftRefused

DRAFT_ID_HEADER = "X-SciTeX-Draft-Id"
_DRAFT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
_ADDRESS = re.compile(r"[^@\s<>,;\"]+@[^@\s<>,;\"]+\.[^@\s<>,;\"]+")


@dataclass(frozen=True)
class Draft:
    """A built draft: the bytes to APPEND and the IDs that identify it."""

    raw: bytes
    draft_id: str
    message_id: str
    to: str
    subject: str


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


def check_recipients(to: str) -> str:
    """Every recipient must be a plain address; returns the header value."""
    text = _check_line("to", to).strip()
    pairs = getaddresses([text])
    if not text or not pairs:
        raise DraftRefused("to names no recipient")
    for _name, address in pairs:
        if not _ADDRESS.fullmatch(address or ""):
            raise DraftRefused(f"to contains an invalid address: {address!r}")
    return text


def build_draft(
    from_addr: str,
    to: str,
    subject: str,
    body: str,
    attachments: Optional[Sequence] = None,
    in_reply_to: Optional[str] = None,
    references: Optional[Union[str, Sequence[str]]] = None,
    draft_id: Optional[str] = None,
    from_name: Optional[str] = None,
    html_body: Optional[str] = None,
) -> Draft:
    """Return a :class:`Draft` ready for :func:`put_draft`.

    The structure (plain text, optional HTML alternative, inline images,
    attached PDFs) comes from the same builder outgoing notices use, so
    Thunderbird and iPhone Mail show attachments the same way. The draft
    gets a fresh ``Message-ID`` on the sender's domain, a ``Date`` and a
    ``X-SciTeX-Draft-Id`` header (``draft_id``, or a random one) by which
    :func:`list_drafts` recognises drafts this tool placed.
    ``in_reply_to`` / ``references`` make it a reply in the parent's thread.
    """
    sender = _check_line("from", from_addr).strip()
    if not _ADDRESS.fullmatch(sender):
        raise DraftRefused(f"from is not a plain address: {sender!r}")
    recipients = check_recipients(to)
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
    message["Date"] = formatdate(localtime=False, usegmt=True)
    message[DRAFT_ID_HEADER] = draft_id
    return Draft(
        raw=message.as_bytes(),
        draft_id=draft_id,
        message_id=message_id,
        to=recipients,
        subject=subject,
    )


# EOF
