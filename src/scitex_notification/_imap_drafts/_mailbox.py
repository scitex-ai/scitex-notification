#!/usr/bin/env python3
"""Find the server's Drafts folder from a LIST response (RFC 6154 SPECIAL-USE)."""

from __future__ import annotations

from .._imap_archiver._guard import unquote
from .._imap_archiver._trash import _LIST_LINE, decode_mailbox_name, list_entries

# Folder names used when the server does not advertise \Drafts. A name is
# used only when exactly one of them exists. "下書き" is the Japanese
# "Drafts" (modified UTF-7 on the wire).
DRAFTS_FALLBACK_NAMES = ("Drafts", "Draft", "INBOX.Drafts", "INBOX.Draft", "下書き")


class DraftRefused(Exception):
    """The draft cannot be placed safely; nothing more is sent."""


def find_drafts_mailbox(list_lines) -> tuple[str, str]:
    """Return (raw name, how) of the Drafts folder from a LIST response.

    ``how`` is ``"special-use"`` when the server marks exactly one folder
    ``\\Drafts``, or ``"name"`` when exactly one well-known Drafts name
    exists. Raises DraftRefused otherwise, naming the folders it saw. A
    folder is never created.
    """
    entries = [
        (frozenset(f.lower() for f in flags), name)
        for flags, name in list_entries(list_lines)
    ]
    flagged = [name for flags, name in entries if "\\drafts" in flags]
    if len(flagged) == 1:
        return flagged[0], "special-use"
    if len(flagged) > 1:
        raise DraftRefused(f"several folders are marked \\Drafts: {flagged}")
    wanted = {n.casefold() for n in DRAFTS_FALLBACK_NAMES}
    named = [
        name
        for flags, name in entries
        if decode_mailbox_name(name).casefold() in wanted and "\\noselect" not in flags
    ]
    if len(named) == 1:
        return named[0], "name"
    seen = sorted(decode_mailbox_name(name) for _, name in entries)
    raise DraftRefused(
        "no unique Drafts folder (no \\Drafts attribute"
        + (f", several candidates {named}" if named else "")
        + f"); folders: {seen}"
    )


def _entries_with_delimiter(list_lines):
    """LIST response -> (lower-case attributes, delimiter, raw name) per folder."""
    for item in list_lines or []:
        literal = None
        if isinstance(item, tuple):
            item, literal = item[0], item[1]
        match = _LIST_LINE.match(bytes(item).strip()) if item is not None else None
        if not match or match.group("delim") == b"NIL":
            continue
        if literal is not None:
            name = literal.decode("utf-8", "replace")
        else:
            name = unquote(match.group("name").decode("utf-8", "replace"))
        flags = match.group("flags").decode().lower().split()
        yield flags, unquote(match.group("delim").decode()), name


def find_drafts_subfolder(list_lines, drafts: str, subfolder: str) -> str | None:
    """Raw name of the child ``subfolder`` of the ``drafts`` folder, or ``None``.

    The child is ``drafts`` + the hierarchy delimiter the server reports for
    it + ``subfolder`` (the Send Later add-on creates its folder of scheduled
    messages there). Raises DraftRefused when that folder is ``\\Noselect``.
    """
    for flags, delimiter, name in _entries_with_delimiter(list_lines):
        prefix = drafts + delimiter
        if not name.startswith(prefix):
            continue
        if decode_mailbox_name(name[len(prefix) :]) != subfolder:
            continue
        if "\\noselect" in flags:
            raise DraftRefused(f"{decode_mailbox_name(name)!r} cannot be opened")
        return name
    return None


def find_same_named_mailboxes(list_lines, subfolder: str) -> list[str]:
    """Raw names of every folder whose last path component is ``subfolder``.

    Case is ignored: this is for telling the reader where a folder of that
    name sits when it is not the child of the Drafts folder.
    """
    wanted = subfolder.casefold()
    return [
        name
        for _flags, delimiter, name in _entries_with_delimiter(list_lines)
        if decode_mailbox_name(name.rsplit(delimiter, 1)[-1]).casefold() == wanted
    ]


# EOF
