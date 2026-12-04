#!/usr/bin/env python3
"""MCP handlers for the read-only mailbox reader (parity with `email ...` CLI)."""

from __future__ import annotations

import asyncio
from typing import Optional

__all__ = [
    "MAIL_TOOL_OPERATIONS",
    "mail_tool_handler",
]

#: MCP tool name -> mailbox operation (same JSON as `scitex-notification email <op> --json`).
MAIL_TOOL_OPERATIONS = {
    "notification_email_list_folders": "list-folders",
    "notification_email_search": "search",
    "notification_email_read": "read",
    "notification_email_save_attachments": "save-attachments",
    "notification_email_check_sent": "check-sent",
    "notification_email_list_drafts": "list-drafts",
    # Writes: dry run unless apply=true; never send, never expunge.
    "notification_email_move": "move",
    "notification_email_trash": "trash",
    "notification_email_flag": "flag",
    "notification_email_draft_create": "draft-create",
}

# MCP argument names that differ from the Python API's.
_RENAMES = {"from": "from_", "limit": "limit_per_folder"}


def _python_kwargs(arguments: dict) -> dict:
    out = {}
    for key, value in (arguments or {}).items():
        if key == "no_counts":
            out["counts"] = not value
            continue
        out[_RENAMES.get(key, key)] = value
    return out


async def mail_tool_handler(name: str, arguments: Optional[dict] = None) -> dict:
    """Run the mailbox operation behind MCP tool ``name`` in a worker thread."""
    from .._mail_reader._service import run_mail_operation

    operation = MAIL_TOOL_OPERATIONS.get(name)
    if operation is None:
        return {"success": False, "error": f"unknown mail tool {name!r}"}
    kwargs = _python_kwargs(arguments or {})
    account = kwargs.pop("account", None)
    return await asyncio.to_thread(run_mail_operation, operation, account, **kwargs)


# EOF
