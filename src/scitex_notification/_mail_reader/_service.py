#!/usr/bin/env python3
"""One entry point shared by the CLI and MCP: open the account, run, log out.

Every operation returns the same JSON-ready shape on both surfaces:
``{"success": True, "account": {...}, ...result}`` or
``{"success": False, "error": "..."}`` (never containing a password).
"""

from __future__ import annotations

import imaplib

from .._imap_archiver._trash import ArchiveRefused
from ._account import load_mail_account, open_mail_account
from ._client import MailReadRefused
from ._folders import list_mail_folders
from ._read import read_mail
from ._save import save_mail_attachments
from ._search import search_mail
from ._sent import check_mail_sent, list_mail_drafts

OPERATIONS = {
    "list-folders": lambda c, **kw: {"folders": list_mail_folders(c, **kw)},
    "search": search_mail,
    "read": read_mail,
    "save-attachments": save_mail_attachments,
    "check-sent": check_mail_sent,
    "list-drafts": list_mail_drafts,
}

#: Write operations (dry run unless ``apply=True``); run on the write-guarded client.
WRITE_OPERATIONS = ("move", "trash", "flag", "draft-create")


def _write_function(operation: str):
    from .._mail_writer import create_draft, flag_mail, move_mail, trash_mail

    return {
        "move": move_mail,
        "trash": trash_mail,
        "flag": flag_mail,
        "draft-create": create_draft,
    }[operation]


def run_mail_operation(operation: str, account: str | None = None, **kwargs) -> dict:
    """Run one mailbox operation and return a result envelope.

    ``operation`` is one of :data:`OPERATIONS` (read-only client) or
    :data:`WRITE_OPERATIONS` (write-guarded client; dry run unless
    ``apply=True``; ``draft-create`` drafts from the account's address).
    Refusals (``MailReadRefused``, guard ``PermissionError``) and IMAP /
    network errors come back as ``success: False`` with a message.
    """
    write = operation in WRITE_OPERATIONS
    func = _write_function(operation) if write else OPERATIONS.get(operation)
    if func is None:
        return {"success": False, "error": f"unknown operation {operation!r}"}
    client = None
    try:
        resolved = load_mail_account(account)
        args = {k: v for k, v in kwargs.items() if v is not None}
        if operation == "draft-create":
            args["from_addr"] = resolved.user
        client = open_mail_account(resolved, write=write)
        result = func(client, **args)
        return {"success": True, "account": resolved.public(), **result}
    except (MailReadRefused, PermissionError, ArchiveRefused) as exc:
        return {"success": False, "error": str(exc), "refused": True}
    except (imaplib.IMAP4.error, OSError) as exc:
        return {"success": False, "error": f"IMAP error: {type(exc).__name__}: {exc}"}
    finally:
        if client is not None:
            try:
                client.logout()
            except (imaplib.IMAP4.error, OSError):
                pass


# EOF
