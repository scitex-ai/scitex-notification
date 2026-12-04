#!/usr/bin/env python3
"""One entry point shared by the CLI and MCP: open the account, run, log out.

Every operation returns the same JSON-ready shape on both surfaces:
``{"success": True, "account": {...}, ...result}`` or
``{"success": False, "error": "..."}`` (never containing a password).
"""

from __future__ import annotations

import imaplib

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


def run_mail_operation(operation: str, account: str | None = None, **kwargs) -> dict:
    """Run one read-only mailbox operation and return a result envelope.

    ``operation`` is one of :data:`OPERATIONS`; ``kwargs`` go to its
    function. Refusals (``MailReadRefused``, guard ``PermissionError``) and
    IMAP / network errors come back as ``success: False`` with a message.
    """
    func = OPERATIONS.get(operation)
    if func is None:
        return {"success": False, "error": f"unknown operation {operation!r}"}
    client = None
    try:
        resolved = load_mail_account(account)
        client = open_mail_account(resolved)
        result = func(client, **{k: v for k, v in kwargs.items() if v is not None})
        return {"success": True, "account": resolved.public(), **result}
    except (MailReadRefused, PermissionError) as exc:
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
