#!/usr/bin/env python3
"""Opt-in archiving of already-processed mail into the server's Trash.

A reply inbox read by an agent (EXAMINE + BODY.PEEK, a local UID cursor)
fills up. This subpackage moves the messages that were both *reported* (UID
at or below the reader's cursor) and *read* (``\\Seen``) into the folder the
server marks ``\\Trash`` (RFC 6154 SPECIAL-USE), so the mailbox owner can
still restore them. It never deletes permanently:

* ``UID MOVE`` (RFC 6851) when offered; otherwise ``UID COPY`` +
  ``UID STORE +FLAGS.SILENT (\\Deleted)`` + ``UID EXPUNGE`` (RFC 4315
  UIDPLUS), which removes only the copied UIDs. A server with neither is
  refused: a plain EXPUNGE could remove other ``\\Deleted`` mail.
* Every IMAP command passes :func:`check_imap_command`. Read-only by default
  (STORE, COPY, MOVE, EXPUNGE, APPEND, SELECT, CLOSE and ``\\Seen``-setting
  fetches are refused before they reach the wire); an applied archive opens
  only the four UID commands above, for its approved UIDs, into the Trash.
* A dry run (the default) uses EXAMINE and lists what would move. Applying
  logs one JSON line per UID (UID, UIDVALIDITY, SHA-256 of the Message-ID;
  never the address or subject) to a 0600 file.
"""

from ._archive import ArchivePlan, archive_processed, describe_plan
from ._guard import GuardedIMAP4, GuardedIMAP4_SSL, check_imap_command
from ._move import append_archive_log, move_method, move_to_trash
from ._select import ArchiveCandidate, parse_fetch_metadata, plan_archive
from ._trash import (
    TRASH_FALLBACK_NAMES,
    ArchiveRefused,
    decode_mailbox_name,
    find_trash_mailbox,
)

__all__ = [
    "ArchiveCandidate",
    "ArchivePlan",
    "ArchiveRefused",
    "GuardedIMAP4",
    "GuardedIMAP4_SSL",
    "TRASH_FALLBACK_NAMES",
    "append_archive_log",
    "archive_processed",
    "check_imap_command",
    "decode_mailbox_name",
    "describe_plan",
    "find_trash_mailbox",
    "move_method",
    "move_to_trash",
    "parse_fetch_metadata",
    "plan_archive",
]

# EOF
