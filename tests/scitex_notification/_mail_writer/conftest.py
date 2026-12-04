"""Reuse the drafts tests' real loopback IMAP server (TCP, imaplib end to end)."""

from __future__ import annotations

from .._imap_drafts.conftest import imap_server, mailbox  # noqa: F401
