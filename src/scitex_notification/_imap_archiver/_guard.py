#!/usr/bin/env python3
"""IMAP command guard: read-only by default, a narrow archive allowance on request."""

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


def _check_archive_uid(sub: str, args, approved_uids, destination) -> None:
    if len(args) < 2 or not uid_set(args[1]) <= set(approved_uids):
        raise PermissionError(f"refusing UID {sub} outside the approved UIDs")
    if sub in ("MOVE", "COPY"):
        if len(args) != 3 or unquote(args[2]) != destination:
            raise PermissionError(f"refusing UID {sub} to anything but the Trash")
    elif sub == "STORE":
        if [str(a).upper() for a in args[2:]] != ["+FLAGS.SILENT", "(\\DELETED)"]:
            raise PermissionError("UID STORE may only add \\Deleted")
    elif len(args) != 2:  # EXPUNGE takes exactly one UID set
        raise PermissionError("UID EXPUNGE takes one UID set")


def check_imap_command(
    name: str,
    *args,
    approved_uids: Iterable[int] = (),
    destination: str | None = None,
) -> None:
    """Raise PermissionError unless the command is allowed.

    With no ``destination`` the policy is read-only: STORE, COPY, MOVE,
    EXPUNGE, APPEND, SELECT, CLOSE (which expunges) and fetches that set
    ``\\Seen`` are refused. With a ``destination`` (an approved archive) it
    also allows SELECT and UID MOVE / COPY / STORE / EXPUNGE, for
    ``approved_uids`` only, into ``destination`` only, and STORE only as
    ``+FLAGS.SILENT (\\Deleted)``.
    """
    # Newer imaplib passes arguments as already-quoted bytes; judge them as text.
    args = tuple(
        a.decode("utf-8", "replace") if isinstance(a, bytes) else a for a in args
    )
    name = str(name).upper()
    archive = destination is not None
    if name == "SELECT" and archive:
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
    _check_archive_uid(sub, args, approved_uids, destination)


class _GuardMixin:
    """Route every IMAP command through :func:`check_imap_command`.

    Read-only until :meth:`approve_archive` names the UIDs and the Trash
    folder of an applied archive; :meth:`revoke_archive` closes it again.
    """

    _approved_uids: frozenset[int] = frozenset()
    _destination: str | None = None

    def approve_archive(self, uids: Iterable[int], destination: str) -> None:
        self._approved_uids = frozenset(int(u) for u in uids)
        self._destination = destination

    def revoke_archive(self) -> None:
        self._approved_uids = frozenset()
        self._destination = None

    @property
    def archive_approved(self) -> bool:
        return self._destination is not None

    def _simple_command(self, name, *args):
        check_imap_command(
            name,
            *args,
            approved_uids=self._approved_uids,
            destination=self._destination,
        )
        return super()._simple_command(name, *args)


class GuardedIMAP4_SSL(_GuardMixin, imaplib.IMAP4_SSL):
    """IMAP4_SSL that refuses mailbox-changing commands unless approved."""


class GuardedIMAP4(_GuardMixin, imaplib.IMAP4):
    """Plain IMAP4 variant (loopback tests, STARTTLS callers)."""


def is_guarded(client) -> bool:
    return isinstance(client, _GuardMixin)


# EOF
