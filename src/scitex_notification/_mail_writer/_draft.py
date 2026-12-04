#!/usr/bin/env python3
"""Create a draft in the \\Drafts special-use folder (APPEND with \\Draft); never send.

The message is built by :func:`scitex_notification.build_draft`, the same
MIME builder ``drafts put`` uses (plain text, inline images, attached PDF /
ZIP / Office files, reply threading, ``X-SciTeX-Draft-Id``).
"""

from __future__ import annotations

import re
from pathlib import Path

from .._imap_archiver._guard import quote_mailbox
from .._imap_drafts import DraftRefused, build_draft
from .._mail_reader._client import MailReadRefused
from .._mail_reader._folders import examine, find_role, list_folders
from ._audit import check_audit_writable, write_audit
from ._guard import Allowance
from ._ops import require_writer

DRAFT_FLAGS = "(\\Draft \\Seen)"
MAX_BODY_BYTES = 1_024 * 1_024
_APPENDUID = re.compile(rb"\[APPENDUID (\d+) (\d+)\]", re.IGNORECASE)


def read_body_file(path) -> str:
    raw = Path(path).read_bytes()
    if len(raw) > MAX_BODY_BYTES:
        raise MailReadRefused(f"body file exceeds {MAX_BODY_BYTES} bytes")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise MailReadRefused("body file must be UTF-8") from None


def create_draft(
    client,
    from_addr: str,
    to: str,
    subject: str,
    body: str | None = None,
    body_file=None,
    attachments=None,
    in_reply_to: str | None = None,
    references=None,
    draft_id: str | None = None,
    from_name: str | None = None,
    apply: bool = False,
    audit_path=None,
) -> dict:
    """Build a draft and, with ``apply``, APPEND it to \\Drafts flagged \\Draft."""
    require_writer(client)
    if body is None:
        if body_file is None:
            raise MailReadRefused("give body or body_file")
        body = read_body_file(body_file)
    try:
        draft = build_draft(
            from_addr=from_addr,
            to=to,
            subject=subject,
            body=body,
            attachments=list(attachments) if attachments else None,
            in_reply_to=in_reply_to,
            references=list(references) if references else None,
            draft_id=draft_id,
            from_name=from_name,
        )
    except DraftRefused as exc:
        raise MailReadRefused(str(exc)) from None
    drafts = find_role(list_folders(client), "\\Drafts")
    if drafts is None:
        raise MailReadRefused("no \\Drafts folder found")
    plan = {
        "op": "draft-create",
        "folder": drafts["display"],
        "to": draft.to,
        "subject": draft.subject,
        "message_id": draft.message_id,
        "draft_id": draft.draft_id,
        "bytes": len(draft.raw),
        "attachments": [Path(a).name for a in attachments or ()],
        "reply": bool(in_reply_to),
    }
    if not apply:
        return {"dry_run": True, "applied": False, "plan": plan}
    audit = check_audit_writable(audit_path)
    client.approve(Allowance(kind="append", folder=drafts["name"]))
    try:
        status, data = client.append(
            quote_mailbox(drafts["name"]), DRAFT_FLAGS, None, draft.raw
        )
    finally:
        client.revoke()
    ok = status == "OK"
    uid = None
    match = _APPENDUID.search(b" ".join(d for d in data or [] if isinstance(d, bytes)))
    if match:
        uid = int(match.group(2))
    elif ok:  # no UIDPLUS: find it by Message-ID
        examine(client, drafts)
        status_s, found = client.uid(
            "SEARCH", "HEADER", "Message-ID", f'"{draft.message_id}"'
        )
        words = b" ".join(d for d in found or [] if isinstance(d, bytes)).split()
        uids = [int(w) for w in words if w.isdigit()]
        uid = uids[-1] if status_s == "OK" and uids else None
    write_audit(
        {
            "op": "draft-create",
            "folder": drafts["display"],
            "uid": uid,
            "to": draft.to,
            "message_id": draft.message_id,
            "subject": draft.subject,
            "result": "ok" if ok else f"server said {status}",
        },
        audit,
    )
    if not ok:
        raise MailReadRefused("the server refused APPEND; nothing was placed")
    return {
        "dry_run": False,
        "applied": True,
        "plan": plan,
        "uid": uid,
        "audit_log": str(audit),
    }


# EOF
