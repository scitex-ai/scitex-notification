#!/usr/bin/env python3
"""Write guard: everything but sending and permanent deletion, one approval at a time.

Allowed, each only inside a one-shot :class:`Allowance` naming the folder,
UIDs and destination:

* ``SELECT`` of the approved source folder (MOVE / STORE need read-write);
* ``UID MOVE`` / ``UID COPY`` of the approved UIDs to the approved folder;
* ``UID STORE +FLAGS.SILENT`` / ``-FLAGS.SILENT`` of the approved flags;
* ``APPEND`` to the approved Drafts folder, flagged ``\\Draft`` (``\\Seen``
  optional).

Always refused, approval or not: ``EXPUNGE``, ``UID EXPUNGE``, ``CLOSE``
(it expunges), ``DELETE`` / ``RENAME`` / ``CREATE`` of folders, any
argument carrying ``\\Deleted``, sequence-number ``STORE`` / ``COPY`` /
``MOVE``, and fetches that would set ``\\Seen``. Everything else falls back
to the read-only policy. There is no SMTP code in this package path.
"""

from __future__ import annotations

import imaplib
import re
from dataclasses import dataclass, field

from .._imap_archiver._guard import check_imap_command, uid_set, unquote

NEVER = frozenset(
    {"EXPUNGE", "CLOSE", "DELETE", "RENAME", "CREATE", "SUBSCRIBE", "UNSUBSCRIBE"}
)
STORE_MODES = frozenset({"+FLAGS.SILENT", "-FLAGS.SILENT"})
SETTABLE_SYSTEM_FLAGS = frozenset({"\\SEEN", "\\FLAGGED", "\\ANSWERED"})
_KEYWORD = re.compile(r"[A-Za-z0-9$_][A-Za-z0-9$_.\-]{0,63}")
_DRAFT_FLAGS = frozenset({"\\DRAFT", "\\SEEN"})


def check_flag(flag: str) -> str:
    """A flag the writer may set or clear: \\Seen, \\Flagged, \\Answered or a keyword."""
    text = str(flag or "").strip()
    if text.upper() == "\\DELETED":
        raise PermissionError("refusing \\Deleted: deleting means MOVE to Trash")
    if text.startswith("\\"):
        if text.upper() not in SETTABLE_SYSTEM_FLAGS:
            raise PermissionError(f"refusing system flag {text}")
        return "\\" + text[1:].capitalize()
    if not _KEYWORD.fullmatch(text):
        raise PermissionError(f"not a valid IMAP keyword: {text!r}")
    return text


@dataclass(frozen=True)
class Allowance:
    """One approved write: ``kind`` is move, copy, flag or append."""

    kind: str
    folder: str  # wire name: source folder (move/copy/flag) or Drafts (append)
    uids: frozenset = frozenset()
    destination: str | None = None
    flags: frozenset = field(default_factory=frozenset)


def _flags_in(text: str) -> set[str]:
    return {w.upper() for w in str(text or "").strip().strip("()").split()}


def check_write_command(name: str, *args, allowance: Allowance | None = None) -> None:
    """Raise PermissionError unless the command is allowed under ``allowance``."""
    args = tuple(
        a.decode("utf-8", "replace") if isinstance(a, bytes) else a for a in args
    )
    name = str(name).upper()
    joined = " ".join(str(a) for a in args if a is not None).upper()
    if name in NEVER:
        raise PermissionError(f"refusing IMAP {name}: no permanent deletion")
    if "\\DELETED" in joined and name in ("STORE", "UID", "APPEND"):
        raise PermissionError("refusing \\Deleted: deleting means MOVE to Trash")
    if name in ("STORE", "COPY", "MOVE"):
        raise PermissionError(f"refusing sequence-number {name}; UID commands only")
    if name == "SELECT":
        if (
            allowance
            and allowance.kind != "append"
            and args
            and unquote(args[0]) == allowance.folder
        ):
            return
        raise PermissionError("refusing SELECT outside an approved write")
    if name == "APPEND":
        mailbox, flags = (list(args) + [None, None])[:2]
        words = _flags_in(flags)
        if not (
            allowance
            and allowance.kind == "append"
            and mailbox is not None
            and unquote(mailbox) == allowance.folder
        ):
            raise PermissionError("refusing APPEND outside the approved Drafts folder")
        if "\\DRAFT" not in words or not words <= _DRAFT_FLAGS:
            raise PermissionError("APPEND must carry \\Draft (and at most \\Seen)")
        return
    sub = str(args[0]).upper() if name == "UID" and args else ""
    if sub == "EXPUNGE":
        raise PermissionError("refusing UID EXPUNGE: no permanent deletion")
    if sub in ("MOVE", "COPY"):
        if not (allowance and allowance.kind == sub.lower()):
            raise PermissionError(f"refusing UID {sub} outside an approved write")
        if len(args) != 3 or not uid_set(args[1]) <= set(allowance.uids):
            raise PermissionError(f"refusing UID {sub} outside the approved UIDs")
        if unquote(args[2]) != allowance.destination:
            raise PermissionError(f"refusing UID {sub} to an unapproved folder")
        return
    if sub == "STORE":
        if not (allowance and allowance.kind == "flag"):
            raise PermissionError("refusing UID STORE outside an approved write")
        if len(args) != 4 or not uid_set(args[1]) <= set(allowance.uids):
            raise PermissionError("refusing UID STORE outside the approved UIDs")
        if str(args[2]).upper() not in STORE_MODES:
            raise PermissionError("UID STORE must be +FLAGS.SILENT or -FLAGS.SILENT")
        wanted = {f.upper() for f in allowance.flags}
        if not _flags_in(args[3]) or not _flags_in(args[3]) <= wanted:
            raise PermissionError("refusing UID STORE of unapproved flags")
        return
    check_imap_command(name, *args)  # read-only policy for everything else


class _WriteGuardMixin:
    """Route every command through :func:`check_write_command` with the current allowance."""

    _allowance: Allowance | None = None

    def approve(self, allowance: Allowance) -> None:
        self._allowance = allowance

    def revoke(self) -> None:
        self._allowance = None

    def _simple_command(self, name, *args):
        allowance = self._allowance
        if str(name).upper() == "APPEND":
            self._allowance = None  # one APPEND per approval
        try:
            check_write_command(name, *args, allowance=allowance)
        except PermissionError:
            self.literal = None  # imaplib.append() parks the message here
            raise
        return super()._simple_command(name, *args)


class WriteGuardedIMAP4_SSL(_WriteGuardMixin, imaplib.IMAP4_SSL):
    """Implicit-TLS IMAP that can organise mail but never expunge or send."""


class WriteGuardedIMAP4(_WriteGuardMixin, imaplib.IMAP4):
    """Plain-socket variant for loopback test servers only."""


def is_write_guarded(client) -> bool:
    return isinstance(client, _WriteGuardMixin)


# EOF
