#!/usr/bin/env python3
"""Organise a mailbox: move, trash, flag, create drafts. Never send, never expunge.

Scope (operator, 2026-12-04): everything except sending and permanent
deletion. "Delete" means MOVE to the \\Trash folder.

* :class:`WriteGuardedIMAP4_SSL` writes only inside a one-shot
  :class:`Allowance` (one folder, the planned UIDs, one destination or one
  Drafts APPEND). EXPUNGE, UID EXPUNGE, CLOSE, folder DELETE / RENAME /
  CREATE and any ``\\Deleted`` flag are refused before they reach the wire.
  There is no SMTP code here.
* Every operation is a dry run unless ``apply=True``; an applied one
  appends a JSON line (who, when, op, folder, uid, message-id, subject,
  result) to a 0600 audit log.
"""

from ._audit import audit_log_path, write_audit
from ._draft import create_draft
from ._guard import (
    Allowance,
    WriteGuardedIMAP4,
    WriteGuardedIMAP4_SSL,
    check_flag,
    check_write_command,
    is_write_guarded,
)
from ._ops import flag_mail, move_mail, plan_move_method, trash_mail

__all__ = [
    "Allowance",
    "WriteGuardedIMAP4",
    "WriteGuardedIMAP4_SSL",
    "audit_log_path",
    "check_flag",
    "check_write_command",
    "create_draft",
    "flag_mail",
    "is_write_guarded",
    "move_mail",
    "plan_move_method",
    "trash_mail",
    "write_audit",
]

# EOF
