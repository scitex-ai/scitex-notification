#!/usr/bin/env python3
"""Find the server's Drafts folder from a LIST response (RFC 6154 SPECIAL-USE)."""

from __future__ import annotations

from .._imap_archiver._trash import decode_mailbox_name, list_entries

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


# EOF
