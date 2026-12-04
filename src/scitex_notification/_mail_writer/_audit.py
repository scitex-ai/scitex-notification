#!/usr/bin/env python3
"""Audit trail for mailbox writes: one JSON line per applied operation (0600)."""

from __future__ import annotations

import datetime as dt
import getpass
import os
from pathlib import Path

from .._imap_archiver._move import append_archive_log

ENV_LOG = "SCITEX_NOTIFICATION_MAIL_AUDIT_LOG"


def audit_log_path() -> Path:
    """``$SCITEX_NOTIFICATION_MAIL_AUDIT_LOG``, else ``$SCITEX_DIR/notification/runtime/mail-writes/audit.jsonl``."""
    if os.environ.get(ENV_LOG):
        return Path(os.environ[ENV_LOG]).expanduser()
    base = os.environ.get("SCITEX_DIR")
    root = Path(base).expanduser() if base else Path.home() / ".scitex"
    return root / "notification" / "runtime" / "mail-writes" / "audit.jsonl"


def actor() -> str:
    """Who: the fleet agent id when set, else the OS user."""
    agent = os.environ.get("SCITEX_CARDS_AGENT_ID", "").strip()
    try:
        user = getpass.getuser()
    except (KeyError, OSError):
        user = "unknown"
    return f"{agent} ({user})" if agent else user


def write_audit(record: dict, path: Path | None = None) -> Path:
    """Append ``record`` with ``who`` and ``when`` to the 0600 audit log; return its path."""
    path = Path(path) if path else audit_log_path()
    line = {
        "when": dt.datetime.now(dt.timezone.utc).isoformat(),
        "who": actor(),
        **record,
    }
    append_archive_log(path, [line])
    return path


def check_audit_writable(path: Path | None = None) -> Path:
    """Fail before any write when the audit log cannot be appended to."""
    path = Path(path) if path else audit_log_path()
    append_archive_log(path, [])
    return path


# EOF
