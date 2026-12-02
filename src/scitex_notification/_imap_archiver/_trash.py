#!/usr/bin/env python3
"""Find the server's Trash folder from a LIST response (RFC 6154 SPECIAL-USE)."""

from __future__ import annotations

import base64
import re

from ._guard import unquote

# Folder names used when the server does not advertise \Trash. A name is
# used only when exactly one of them exists. "削除済みアイテム" is the
# Japanese "Deleted Items" (modified UTF-7 on the wire).
TRASH_FALLBACK_NAMES = (
    "Trash",
    "Deleted Items",
    "Deleted Messages",
    "INBOX.Trash",
    "削除済みアイテム",
    "ゴミ箱",
)


class ArchiveRefused(Exception):
    """The archive cannot proceed safely; nothing more is sent."""


def decode_mailbox_name(raw: str) -> str:
    """Modified UTF-7 (RFC 3501 5.1.3) -> str, for display and name matching."""

    def repl(match):
        chunk = match.group(1)
        if not chunk:
            return "&"
        data = chunk.replace(",", "/")
        data += "=" * (-len(data) % 4)
        try:
            return base64.b64decode(data).decode("utf-16-be")
        except (ValueError, UnicodeDecodeError):
            return match.group(0)

    return re.sub(r"&([A-Za-z0-9+,]*)-", repl, raw)


_LIST_LINE = re.compile(
    rb'^\((?P<flags>[^)]*)\)\s+(?P<delim>"(?:[^"\\]|\\.)*"|NIL)\s+(?P<name>.+)$'
)


def list_entries(lines) -> list[tuple[frozenset[str], str]]:
    """imaplib LIST response -> [(attributes, raw mailbox name)]; literals handled."""
    entries = []
    for item in lines or []:
        if item is None:
            continue
        literal = None
        if isinstance(item, tuple):  # (b'(\\Flags) "/" {5}', b'Trash')
            item, literal = item[0], item[1]
        match = _LIST_LINE.match(bytes(item).strip())
        if not match:
            continue
        flags = frozenset(match.group("flags").decode().split())
        if literal is not None:
            name = literal.decode("utf-8", "replace")
        else:
            name = unquote(match.group("name").decode("utf-8", "replace"))
        entries.append((flags, name))
    return entries


def _lower(flags) -> set[str]:
    return {f.lower() for f in flags}


def find_trash_mailbox(list_lines) -> tuple[str, str]:
    """Return (raw name, how) of the Trash folder from a LIST response.

    ``how`` is ``"special-use"`` when the server marks exactly one folder
    ``\\Trash``, or ``"name"`` when exactly one well-known Trash name exists.
    Raises ArchiveRefused otherwise, naming the folders it saw.
    """
    entries = list_entries(list_lines)
    flagged = [name for flags, name in entries if "\\trash" in _lower(flags)]
    if len(flagged) == 1:
        return flagged[0], "special-use"
    if len(flagged) > 1:
        raise ArchiveRefused(f"several folders are marked \\Trash: {flagged}")
    wanted = {n.casefold() for n in TRASH_FALLBACK_NAMES}
    named = [
        name
        for flags, name in entries
        if decode_mailbox_name(name).casefold() in wanted
        and "\\noselect" not in _lower(flags)
    ]
    if len(named) == 1:
        return named[0], "name"
    seen = sorted(decode_mailbox_name(name) for _, name in entries)
    raise ArchiveRefused(
        "no unique Trash folder (no \\Trash attribute"
        + (f", several candidates {named}" if named else "")
        + f"); folders: {seen}"
    )


# EOF
