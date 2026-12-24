#!/usr/bin/env python3
"""IMAP command guard: read-only by default; narrow archive, filing or draft allowances on request."""

from __future__ import annotations

import imaplib
import re
import ssl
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
# BODY[...], BINARY[...] and RFC822 / RFC822.TEXT set \Seen; the .PEEK forms,
# RFC822.SIZE, RFC822.HEADER and FLAGS do not.
_SEEN_SETTING_FETCH = re.compile(r"(?:BODY|BINARY)\[|\bRFC822(\.TEXT)?(?=[\s)]|$)")
# An argument is one line of plain text.
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
MAX_RANGE = 10000
# Flags a draft may carry on APPEND: \Draft is required, \Seen optional.
_DRAFT_FLAGS = frozenset({"\\DRAFT", "\\SEEN"})
# System flags a re-appended copy of an existing draft may keep. \Deleted and
# \Recent are never among them; keywords are kept only when approved.
_COPY_SYSTEM_FLAGS = frozenset({"\\DRAFT", "\\SEEN", "\\ANSWERED", "\\FLAGGED"})


def _text(value) -> str:
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)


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


# Keywords of ours (mail tags): lower case, so never a system flag ("\\Seen") and
# never a name another program uses ("$Forwarded", "Junk").
KEYWORD = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+")


def _check_keyword_store(sub: str, args, approved_uids, keywords) -> None:
    """UID STORE that adds or removes exactly one approved keyword, nothing else."""
    if sub != "STORE":
        raise PermissionError(f"refusing UID {sub}: this approval allows tagging only")
    if len(args) != 4 or not uid_set(args[1]) <= set(approved_uids):
        raise PermissionError("refusing UID STORE outside the approved UIDs")
    if str(args[2]).upper() not in ("+FLAGS.SILENT", "-FLAGS.SILENT"):
        raise PermissionError("UID STORE may only add or remove a keyword")
    match = re.fullmatch(r"\(([^() ]+)\)", str(args[3]))
    if not match or not KEYWORD.fullmatch(match[1]) or match[1] not in keywords:
        raise PermissionError("UID STORE may name one approved keyword only")


def _check_append(args, append_to, append_flags=None) -> None:
    """APPEND only into ``append_to`` (the Drafts folder), flagged ``\\Draft``.

    With ``append_flags`` (the copy of an existing draft keeps its flags) the
    APPEND must carry exactly those flags, and none of them may be
    ``\\Deleted``, ``\\Recent`` or another system flag outside
    ``_COPY_SYSTEM_FLAGS``.
    """
    if append_to is None:
        raise PermissionError("refusing IMAP APPEND")
    mailbox, flags = (list(args) + [None, None])[:2]
    if mailbox is None or unquote(mailbox) != append_to:
        raise PermissionError("refusing APPEND to anything but the Drafts folder")
    words = {w.upper() for w in str(flags or "").strip("()").split()}
    if append_flags is not None:
        wanted = {str(f).upper() for f in append_flags}
        system = {w for w in wanted if w.startswith("\\")}
        if not system <= _COPY_SYSTEM_FLAGS:
            raise PermissionError("APPEND may not carry \\Deleted or \\Recent")
        if words != wanted:
            raise PermissionError("APPEND must carry exactly the approved flags")
        return
    if "\\DRAFT" not in words or not words <= _DRAFT_FLAGS:
        raise PermissionError("APPEND must carry the \\Draft flag (and at most \\Seen)")


def check_imap_command(
    name: str,
    *args,
    approved_uids: Iterable[int] = (),
    destination: str | None = None,
    append_to: str | None = None,
    move_only: bool = False,
    append_flags: Iterable[str] | None = None,
    select_only: str | None = None,
    selected: str | None = None,
    keywords: Iterable[str] = (),
    create: str | None = None,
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
    ``append_flags`` (re-appending an existing draft with its own flags)
    replaces the flag rule: exactly those flags, never ``\\Deleted``.

    With ``select_only`` (an approved move of drafts to Trash) the archive
    allowance is narrowed to one source folder: SELECT is allowed for that
    folder only, and UID MOVE / COPY / STORE / EXPUNGE only while
    ``selected`` (the folder the session last opened with SELECT) is that
    folder.

    With ``keywords`` (approved mail tags, always with ``select_only``) it
    allows SELECT of that folder and, there, UID STORE that adds or removes
    one of these keywords on ``approved_uids``. No system flag can be
    touched and nothing can be moved, copied or expunged.

    With ``create`` (one approved new folder) it allows CREATE and SUBSCRIBE
    of exactly that name; DELETE and RENAME stay refused.
    """
    # Newer imaplib passes arguments as already-quoted bytes; judge them as text.
    args = tuple(
        a.decode("utf-8", "replace") if isinstance(a, bytes) else a for a in args
    )
    if any(_CONTROL.search(str(a)) for a in (name, *args)):
        raise PermissionError("IMAP arguments may not contain control characters")
    name = str(name).upper()
    keywords = frozenset(keywords)
    tagging = bool(keywords)
    if tagging and (destination is not None or select_only is None):
        raise PermissionError("tagging needs one source folder and no destination")
    archive = destination is not None
    if name == "SELECT" and (archive or tagging):
        if select_only is not None and (
            len(args) != 1 or unquote(args[0]) != select_only
        ):
            raise PermissionError("refusing SELECT of anything but the approved folder")
        return
    if name == "APPEND":
        _check_append(args, append_to, append_flags)
        return
    if name in ("CREATE", "SUBSCRIBE") and create is not None:
        if len(args) != 1 or unquote(args[0]) != create:
            raise PermissionError(f"refusing {name} of anything but the approved folder")
        return
    if name not in _READ_ONLY_VERBS:
        raise PermissionError(f"refusing IMAP {name}")
    _check_fetch(name, args)
    if name != "UID":
        return
    sub = str(args[0]).upper() if args else ""
    if sub in _READ_ONLY_UID:
        return
    if tagging:
        if selected != select_only:
            raise PermissionError(f"refusing UID {sub} outside the approved folder")
        _check_keyword_store(sub, args, approved_uids, keywords)
        return
    if not archive or sub not in _ARCHIVE_UID:
        raise PermissionError(f"refusing UID {sub or '(none)'}")
    if select_only is not None and selected != select_only:
        raise PermissionError(f"refusing UID {sub} outside the approved source folder")
    _check_archive_uid(sub, args, approved_uids, destination, move_only)


class _GuardMixin:
    """Route every IMAP command through :func:`check_imap_command`.

    Read-only until :meth:`approve_archive` names the UIDs and the Trash
    folder of an applied archive; :meth:`revoke_archive` closes it again.
    :meth:`approve_move` is the narrower filing allowance: UID MOVE only,
    for the named UIDs, into the named folder (no COPY, STORE or EXPUNGE).
    :meth:`approve_draft_append` opens exactly one APPEND into the Drafts
    folder; that APPEND spends the allowance, whatever its outcome.
    :meth:`approve_draft_trash` is the archive allowance bound to one source
    folder: SELECT of that folder only, and the UID move commands only while
    it is the folder the session opened with SELECT.
    """

    _approved_uids: frozenset[int] = frozenset()
    _destination: str | None = None
    _append_to: str | None = None
    _append_flags: frozenset[str] | None = None
    _move_only: bool = False
    _select_only: str | None = None
    _selected: str | None = None
    _keywords: frozenset[str] = frozenset()
    _create: str | None = None

    def approve_create(self, folder: str) -> None:
        """Allow CREATE and SUBSCRIBE of ``folder`` until :meth:`revoke_create`."""
        name = unquote(folder)
        if not name or name.upper() == "INBOX" or _CONTROL.search(name):
            raise PermissionError("not a folder name that may be created")
        self._create = name

    def revoke_create(self) -> None:
        self._create = None

    def approve_keywords(
        self, uids: Iterable[int], folder: str, keywords: Iterable[str]
    ) -> None:
        """Allow adding or removing ``keywords`` on ``uids`` in ``folder`` only."""
        wanted = frozenset(keywords)
        if not wanted or not all(KEYWORD.fullmatch(word) for word in wanted):
            raise PermissionError(f"not a keyword of ours: {sorted(wanted)}")
        self.revoke_archive()
        self.revoke_draft_append()
        self._approved_uids = frozenset(int(u) for u in uids)
        self._select_only = folder
        self._keywords = wanted

    def approve_draft_append(self, drafts_mailbox: str, flags=None) -> None:
        """One APPEND into ``drafts_mailbox``; ``flags``: exactly these flags."""
        self._append_to = unquote(drafts_mailbox)
        self._append_flags = None if flags is None else frozenset(flags)

    def revoke_draft_append(self) -> None:
        self._append_to = None
        self._append_flags = None

    def approve_draft_trash(self, uids: Iterable[int], source: str, trash: str) -> None:
        """Allow moving ``uids`` from ``source`` (SELECTed) into ``trash`` only."""
        self.approve_archive(uids, trash)
        self._select_only = source

    def approve_archive(self, uids: Iterable[int], destination: str) -> None:
        self._approved_uids = frozenset(int(u) for u in uids)
        self._destination = destination
        self._move_only = False
        self._select_only = None
        self._keywords = frozenset()

    def approve_move(
        self, uids: Iterable[int], destination: str, source: str | None = None
    ) -> None:
        """Allow SELECT and ``UID MOVE`` of ``uids`` into ``destination`` only.

        With ``source`` only that folder can be SELECTed and moved from.
        """
        self._approved_uids = frozenset(int(u) for u in uids)
        self._destination = destination
        self._move_only = True
        self._select_only = source
        self._keywords = frozenset()

    def revoke_archive(self) -> None:
        self._approved_uids = frozenset()
        self._destination = None
        self._move_only = False
        self._select_only = None
        self._keywords = frozenset()

    revoke_move = revoke_keywords = revoke_archive

    @property
    def archive_approved(self) -> bool:
        return self._destination is not None

    def _simple_command(self, name, *args):
        verb = str(name).upper()
        append_to, append_flags = self._append_to, self._append_flags
        if verb == "APPEND":  # one APPEND per approval
            self._append_to = self._append_flags = None
        selected = self._selected
        if verb in ("SELECT", "EXAMINE", "UNSELECT"):
            self._selected = None  # known again only after a SELECT that succeeds
        try:
            check_imap_command(
                name,
                *args,
                approved_uids=self._approved_uids,
                destination=self._destination,
                append_to=append_to,
                move_only=self._move_only,
                append_flags=append_flags,
                select_only=self._select_only,
                selected=selected,
                keywords=self._keywords,
                create=self._create,
            )
        except PermissionError:
            # imaplib.append() stores the message in self.literal before it
            # gets here; drop it, or the next command would carry it.
            self.literal = None
            raise
        result = super()._simple_command(name, *args)
        if verb == "SELECT" and result[0] == "OK" and args:
            self._selected = unquote(_text(args[0]))
        return result


class GuardedIMAP4_SSL(_GuardMixin, imaplib.IMAP4_SSL):
    """IMAP4_SSL that refuses mailbox-changing commands unless approved.

    The server certificate and host name are verified unless the caller gives
    an ``ssl_context``; imaplib alone would verify nothing.
    """

    def __init__(self, *args, ssl_context=None, **kwargs):
        context = ssl_context or ssl.create_default_context()
        super().__init__(*args, ssl_context=context, **kwargs)


class GuardedIMAP4(_GuardMixin, imaplib.IMAP4):
    """Plain, unencrypted IMAP4 for loopback tests; the guard refuses STARTTLS."""


def is_guarded(client) -> bool:
    return isinstance(client, _GuardMixin)


# EOF
