#!/usr/bin/env python3
"""IMAP command guard: read-only by default; narrow archive, filing or draft allowances on request."""

from __future__ import annotations

import imaplib
import re
from typing import Iterable

_READ_ONLY_VERBS = frozenset(
    {
        "CAPABILITY",
        "LOGIN",
        "LOGOUT",
        "NOOP",
        "EXAMINE",
        "LIST",
        "LSUB",
        "STATUS",
        "NAMESPACE",
        "ID",
        "SEARCH",
        "FETCH",
        "UID",
        "UNSELECT",
    }
)
_READ_ONLY_UID = frozenset({"SEARCH", "FETCH"})
_ARCHIVE_UID = frozenset({"MOVE", "COPY", "STORE", "EXPUNGE"})
# BODY[...] and RFC822 / RFC822.TEXT set \Seen; BODY.PEEK[...], RFC822.SIZE,
# RFC822.HEADER and FLAGS do not.
_SEEN_SETTING_FETCH = re.compile(r"BODY\[|\bRFC822(\.TEXT)?(?=[\s)]|$)")
MAX_RANGE = 10000
# Flags a draft may carry on APPEND: \Draft is required, \Seen optional.
_DRAFT_FLAGS = frozenset({"\\DRAFT", "\\SEEN"})


def uid_set(text) -> set[int]:
    """'3,5:7' -> {3, 5, 6, 7}; '*' or anything open-ended is refused."""
    uids: set[int] = set()
    for piece in str(text).split(","):
        match = re.fullmatch(r"(\d+)(?::(\d+))?", piece.strip())
        if not match:
            raise PermissionError(f"refusing UID set {text!r}")
        low = int(match.group(1))
        high = int(match.group(2) or low)
        low, high = min(low, high), max(low, high)
        if high - low > MAX_RANGE:
            raise PermissionError(f"refusing UID range {piece!r}")
        uids.update(range(low, high + 1))
    return uids


def unquote(name) -> str:
    """'"Deleted Items"' -> 'Deleted Items'; an atom is returned unchanged."""
    text = str(name)
    if len(text) >= 2 and text[0] == text[-1] == '"':
        return text[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return text


def quote_mailbox(raw: str) -> str:
    return '"' + raw.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _check_fetch(name: str, args) -> None:
    if name == "FETCH" or (name == "UID" and args and str(args[0]).upper() == "FETCH"):
        items = " ".join(str(a) for a in args[2 if name == "UID" else 1 :]).upper()
        if _SEEN_SETTING_FETCH.search(items):
            raise PermissionError("fetches use BODY.PEEK only")


def _check_archive_uid(
    sub: str, args, approved_uids, destination, move_only: bool = False
) -> None:
    if move_only and sub != "MOVE":
        raise PermissionError(f"refusing UID {sub}: this approval allows UID MOVE only")
    if len(args) < 2 or not uid_set(args[1]) <= set(approved_uids):
        raise PermissionError(f"refusing UID {sub} outside the approved UIDs")
    if sub in ("MOVE", "COPY"):
        if len(args) != 3 or unquote(args[2]) != destination:
            raise PermissionError(
                f"refusing UID {sub} to anything but the approved folder"
            )
    elif sub == "STORE":
        if [str(a).upper() for a in args[2:]] != ["+FLAGS.SILENT", "(\\DELETED)"]:
            raise PermissionError("UID STORE may only add \\Deleted")
    elif len(args) != 2:  # EXPUNGE takes exactly one UID set
        raise PermissionError("UID EXPUNGE takes one UID set")


def _check_append(args, append_to) -> None:
    """APPEND only into ``append_to`` (the Drafts folder), flagged ``\\Draft``."""
    if append_to is None:
        raise PermissionError("refusing IMAP APPEND")
    mailbox, flags = (list(args) + [None, None])[:2]
    if mailbox is None or unquote(mailbox) != append_to:
        raise PermissionError("refusing APPEND to anything but the Drafts folder")
    words = {w.upper() for w in str(flags or "").strip("()").split()}
    if "\\DRAFT" not in words or not words <= _DRAFT_FLAGS:
        raise PermissionError("APPEND must carry the \\Draft flag (and at most \\Seen)")


def check_imap_command(
    name: str,
    *args,
    approved_uids: Iterable[int] = (),
    destination: str | None = None,
    append_to: str | None = None,
    move_only: bool = False,
) -> None:
    """Raise PermissionError unless the command is allowed.

    With no ``destination`` the policy is read-only: STORE, COPY, MOVE,
    EXPUNGE, APPEND, SELECT, CLOSE (which expunges) and fetches that set
    ``\\Seen`` are refused. With a ``destination`` (an approved archive) it
    also allows SELECT and UID MOVE / COPY / STORE / EXPUNGE, for
    ``approved_uids`` only, into ``destination`` only, and STORE only as
    ``+FLAGS.SILENT (\\Deleted)``. With ``move_only`` (an approved filing
    into a folder of the same mailbox) only SELECT and UID MOVE are added:
    UID COPY, UID STORE and UID EXPUNGE stay refused, so nothing can be
    flagged ``\\Deleted`` or expunged.

    With ``append_to`` (an approved draft placement) it also allows APPEND,
    into that one folder only and flagged ``\\Draft`` (``\\Seen`` optional).
    Nothing else is opened by it: no SELECT, STORE, COPY, MOVE or EXPUNGE.
    """
    # Newer imaplib passes arguments as already-quoted bytes; judge them as text.
    args = tuple(
        a.decode("utf-8", "replace") if isinstance(a, bytes) else a for a in args
    )
    name = str(name).upper()
    archive = destination is not None
    if name == "SELECT" and archive:
        return
    if name == "APPEND":
        _check_append(args, append_to)
        return
    if name not in _READ_ONLY_VERBS:
        raise PermissionError(f"refusing IMAP {name}")
    _check_fetch(name, args)
    if name != "UID":
        return
    sub = str(args[0]).upper() if args else ""
    if sub in _READ_ONLY_UID:
        return
    if not archive or sub not in _ARCHIVE_UID:
        raise PermissionError(f"refusing UID {sub or '(none)'}")
    _check_archive_uid(sub, args, approved_uids, destination, move_only)


class _GuardMixin:
    """Route every IMAP command through :func:`check_imap_command`.

    Read-only until :meth:`approve_archive` names the UIDs and the Trash
    folder of an applied archive; :meth:`revoke_archive` closes it again.
    :meth:`approve_move` is the narrower filing allowance: UID MOVE only,
    for the named UIDs, into the named folder (no COPY, STORE or EXPUNGE).
    :meth:`approve_draft_append` opens exactly one APPEND into the Drafts
    folder; that APPEND spends the allowance, whatever its outcome.
    """

    _approved_uids: frozenset[int] = frozenset()
    _destination: str | None = None
    _append_to: str | None = None
    _move_only: bool = False

    def approve_draft_append(self, drafts_mailbox: str) -> None:
        self._append_to = unquote(drafts_mailbox)

    def revoke_draft_append(self) -> None:
        self._append_to = None

    def approve_archive(self, uids: Iterable[int], destination: str) -> None:
        self._approved_uids = frozenset(int(u) for u in uids)
        self._destination = destination
        self._move_only = False

    def approve_move(self, uids: Iterable[int], destination: str) -> None:
        """Allow SELECT and ``UID MOVE`` of ``uids`` into ``destination`` only."""
        self._approved_uids = frozenset(int(u) for u in uids)
        self._destination = destination
        self._move_only = True

    def revoke_archive(self) -> None:
        self._approved_uids = frozenset()
        self._destination = None
        self._move_only = False

    revoke_move = revoke_archive

    @property
    def archive_approved(self) -> bool:
        return self._destination is not None

    def _simple_command(self, name, *args):
        append_to = self._append_to
        if str(name).upper() == "APPEND":
            self._append_to = None  # one APPEND per approval
        try:
            check_imap_command(
                name,
                *args,
                approved_uids=self._approved_uids,
                destination=self._destination,
                append_to=append_to,
                move_only=self._move_only,
            )
        except PermissionError:
            # imaplib.append() stores the message in self.literal before it
            # gets here; drop it, or the next command would carry it.
            self.literal = None
            raise
        return super()._simple_command(name, *args)


class GuardedIMAP4_SSL(_GuardMixin, imaplib.IMAP4_SSL):
    """IMAP4_SSL that refuses mailbox-changing commands unless approved."""


class GuardedIMAP4(_GuardMixin, imaplib.IMAP4):
    """Plain IMAP4 variant (loopback tests, STARTTLS callers)."""


def is_guarded(client) -> bool:
    return isinstance(client, _GuardMixin)


# EOF
