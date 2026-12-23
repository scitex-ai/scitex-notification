#!/usr/bin/env python3
"""Reply threading: ``Re:`` subjects and RFC 5322 In-Reply-To / References.

Mail clients (Gmail, iPhone Mail, Outlook) put a message into an existing
conversation when it carries ``In-Reply-To`` naming the parent's Message-ID,
``References`` listing the chain, and the parent's subject with one ``Re:``.
These helpers build and check those values; ``send_email`` sets them.
"""

from __future__ import annotations

import re
from typing import Iterable, Optional, Union

MESSAGE_ID = re.compile(r"^<[^<>\s@]+@[^<>\s@]+>$")
_ANY_ID = re.compile(r"<[^<>\s@]+@[^<>\s@]+>")
# Keep the first (thread root) and the newest IDs; long chains are trimmed
# the way common clients do, so the header stays well under line limits.
MAX_REFERENCES = 20
_REPLY_PREFIX = re.compile(
    r"^\s*((re|fwd?|aw|sv|答复|回复|返信|転送)\s*(\[\d+\])?\s*[:：]\s*)+", re.I
)

__all__ = [
    "MAX_REFERENCES",
    "MESSAGE_ID",
    "reply_headers",
    "reply_subject",
    "strip_reply_prefix",
    "thread_references",
]


def strip_reply_prefix(subject: str) -> str:
    """'RE: Re:返信: x' -> 'x' (any run of reply/forward prefixes)."""
    return _REPLY_PREFIX.sub("", " ".join(str(subject or "").split()))


def reply_subject(subject: str) -> str:
    """The subject of a reply: exactly one ``Re: `` before the original."""
    original = strip_reply_prefix(subject)
    if not original:
        raise ValueError("cannot reply to an empty subject")
    return "Re: " + original


def _ids(value: Union[None, str, Iterable[str]]) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return _ANY_ID.findall(value)
    found: list[str] = []
    for item in value:
        found += _ANY_ID.findall(str(item))
    return found


def thread_references(
    parent_message_id: str,
    parent_references: Union[None, str, Iterable[str]] = None,
) -> list[str]:
    """References of a reply: the parent's chain, then the parent (RFC 5322 3.6.4).

    Duplicates are dropped (first occurrence kept); chains longer than
    MAX_REFERENCES keep the root and the newest IDs.
    """
    if not MESSAGE_ID.fullmatch(str(parent_message_id or "")):
        raise ValueError("parent_message_id must look like <local@domain>")
    chain: list[str] = []
    for message_id in _ids(parent_references) + [parent_message_id]:
        if message_id not in chain:
            chain.append(message_id)
    if parent_message_id in chain[:-1]:
        chain.remove(parent_message_id)
        chain.append(parent_message_id)
    if len(chain) > MAX_REFERENCES:
        chain = chain[:1] + chain[-(MAX_REFERENCES - 1) :]
    return chain


def reply_headers(
    in_reply_to: Optional[str],
    references: Union[None, str, Iterable[str]] = None,
) -> dict[str, str]:
    """Checked ``In-Reply-To`` / ``References`` header values (empty when not a reply).

    ``references`` defaults to the parent alone and always ends with it.
    Raises ValueError for anything that is not a ``<local@domain>`` ID.
    """
    if in_reply_to is None:
        if references:
            raise ValueError("references need in_reply_to (the parent Message-ID)")
        return {}
    if not MESSAGE_ID.fullmatch(in_reply_to):
        raise ValueError("in_reply_to must look like <local@domain>")
    if isinstance(references, str) and references.strip() and not _ids(references):
        raise ValueError("references must be <local@domain> IDs")
    chain = thread_references(in_reply_to, references)
    return {"In-Reply-To": in_reply_to, "References": " ".join(chain)}


# EOF
