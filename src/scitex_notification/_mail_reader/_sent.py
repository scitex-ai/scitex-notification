#!/usr/bin/env python3
"""Was a draft sent? Look in the Sent and Drafts folders (read-only)."""

from __future__ import annotations

import re
import unicodedata

from ._client import MailReadRefused, require_read_only
from ._folders import find_role, list_folders
from ._search import search_mail

_REPLY_PREFIX = re.compile(
    r"^\s*((re|fw|fwd|aw|tr|返信|転送)\s*(\[\d+\])?\s*[:：]\s*)+", re.IGNORECASE
)


def normalize_subject(subject: str) -> str:
    """Fold for matching: NFKC, no Re:/Fwd: prefixes, no whitespace, case-folded."""
    text = unicodedata.normalize("NFKC", subject or "")
    text = _REPLY_PREFIX.sub("", text)
    return re.sub(r"\s+", "", text).casefold()


def match_messages(
    messages: list[dict],
    subject: str | None = None,
    to: str | None = None,
    draft_id: str | None = None,
    message_id: str | None = None,
) -> list[dict]:
    """Messages matching a draft, each with ``matched_by``.

    The draft id (``X-SciTeX-Draft-Id``) or Message-ID matches alone.
    Otherwise the folded subject must contain the folded query subject and,
    when ``to`` is given, that address must be among To/Cc. With neither a
    subject nor an id nothing matches.
    """
    want_subject = normalize_subject(subject) if subject else ""
    want_to = (to or "").strip().lower()
    out = []
    for m in messages:
        recipients = [e["address"] for e in m.get("to", []) + m.get("cc", [])]
        reason = None
        if draft_id and m.get("draft_id") == draft_id:
            reason = "draft-id"
        elif message_id and m.get("message_id") == message_id:
            reason = "message-id"
        elif want_subject and want_subject in normalize_subject(m.get("subject", "")):
            if not want_to or want_to in recipients:
                reason = "subject+recipient" if want_to else "subject"
        if reason:
            out.append({**m, "matched_by": reason})
    return out


def _role_folder(client, role: str) -> dict:
    folder = find_role(list_folders(client), role)
    if folder is None:
        raise MailReadRefused(f"no {role} folder found (special-use or common name)")
    return folder


def list_mail_drafts(client, since=None, days=None, limit: int = 300) -> dict:
    """Every message in the Drafts folder in the window (headers only)."""
    require_read_only(client)
    folder = _role_folder(client, "\\Drafts")
    result = search_mail(
        client,
        folders=[folder["name"]],
        since=since,
        days=days,
        limit_per_folder=limit,
    )
    return {**result, "drafts_folder": folder["display"]}


def check_mail_sent(
    client,
    subject: str | None = None,
    to: str | None = None,
    draft_id: str | None = None,
    message_id: str | None = None,
    since=None,
    days=None,
) -> dict:
    """``status``: ``sent`` / ``still-in-drafts`` / ``not-found``, with the matches."""
    require_read_only(client)
    if not (subject or draft_id or message_id):
        raise MailReadRefused(
            "give subject (optionally with to), draft_id or message_id"
        )
    sent_folder = _role_folder(client, "\\Sent")
    drafts_folder = find_role(list_folders(client), "\\Drafts")
    days = 30 if since is None and days is None else days
    sent = search_mail(client, folders=[sent_folder["name"]], since=since, days=days)
    sent_matches = match_messages(sent["messages"], subject, to, draft_id, message_id)
    draft_matches = []
    if drafts_folder is not None:
        drafts = search_mail(
            client, folders=[drafts_folder["name"]], since=since, days=days
        )
        draft_matches = match_messages(
            drafts["messages"], subject, to, draft_id, message_id
        )
    status = (
        "sent" if sent_matches else "still-in-drafts" if draft_matches else "not-found"
    )
    return {
        "status": status,
        "sent_folder": sent_folder["display"],
        "drafts_folder": drafts_folder["display"] if drafts_folder else None,
        "window": sent["window"],
        "sent": sent_matches,
        "drafts": draft_matches,
        "seen_unchanged": True,
    }


# EOF
