#!/usr/bin/env python3
"""MCP tool schemas for mailbox writes (move, trash, flag, draft-create)."""

from __future__ import annotations

__all__ = ["mail_write_tool_schemas"]

_WRITE = (
    " Dry run unless `apply` is true; an applied write appends a 0600 audit "
    "line (who, when, op, folder, uid, message-id, subject). Never sends mail "
    "and never deletes permanently (no EXPUNGE, no \\Deleted)."
)
_COMMON = {
    "account": {
        "type": "string",
        "description": "account under notification.mail_reader.accounts",
    },
    "apply": {"type": "boolean", "default": False},
}
_SOURCE = {
    "folder": {"type": "string", "description": "source folder display name or \\Role"},
    "uid": {"type": "integer", "description": "message UID within folder"},
}
_FLAGS = {
    "type": "array",
    "items": {"type": "string"},
    "description": "\\Seen, \\Flagged, \\Answered or keywords",
}


def mail_write_tool_schemas(types) -> list:
    def tool(name, description, properties, required):
        return types.Tool(
            name=name,
            description=description + _WRITE,
            inputSchema={
                "type": "object",
                "properties": {**_COMMON, **properties},
                "required": list(required),
            },
        )

    return [
        tool(
            "notification_email_move",
            "Move one message to another folder (UID MOVE; UID COPY only when the "
            "server lacks MOVE, reported, original left in place). Same JSON as "
            "`email move --json`.",
            {
                **_SOURCE,
                "to": {"type": "string", "description": "destination folder or \\Role"},
            },
            ("folder", "uid", "to"),
        ),
        tool(
            "notification_email_trash",
            "'Delete' one message by moving it to the \\Trash folder. Same JSON as `email trash --json`.",
            dict(_SOURCE),
            ("folder", "uid"),
        ),
        tool(
            "notification_email_flag",
            "Set and/or clear flags or read status of one message; \\Deleted is "
            "refused. Same JSON as `email flag --json`.",
            {**_SOURCE, "set_flags": _FLAGS, "clear_flags": _FLAGS},
            ("folder", "uid"),
        ),
        tool(
            "notification_email_draft_create",
            "Create a draft in the \\Drafts folder (APPEND with \\Draft) from the "
            "account's address; attachments: PNG/JPEG/WebP inline, PDF, ZIP, "
            "DOCX/XLSX/PPTX, DOC/XLS/PPT. Same JSON as `email draft-create --json`.",
            {
                "to": {"type": "string"},
                "subject": {"type": "string"},
                "body": {
                    "type": "string",
                    "description": "plain-text body (or body_file)",
                },
                "body_file": {"type": "string"},
                "attachments": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 8,
                },
                "in_reply_to": {"type": "string"},
                "references": {"type": "array", "items": {"type": "string"}},
                "draft_id": {"type": "string"},
                "from_name": {"type": "string"},
            },
            ("to", "subject"),
        ),
    ]


# EOF
