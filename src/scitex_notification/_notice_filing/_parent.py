#!/usr/bin/env python3
"""Find the filing parent folder and its subfolders in a LIST response."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .._imap_archiver._trash import decode_mailbox_name
from .._imap_drafts._mailbox import _entries_with_delimiter
from ._config import PARENT_ITSELF

# A destination is never a folder the server gives a special role.
_SPECIAL_USE = frozenset(
    {"\\trash", "\\junk", "\\drafts", "\\sent", "\\all", "\\archive", "\\flagged"}
)
_SEPARATORS = re.compile(r"[\s_-]+")


class FilingRefused(Exception):
    """Filing cannot proceed safely; nothing more is sent, nothing has moved."""


@dataclass(frozen=True)
class FilingFolders:
    """The parent folder and the subfolders a notice may be filed into."""

    parent: str  # raw (wire) name
    delimiter: str
    children: dict[str, str] = field(default_factory=dict)  # relative name -> raw

    @property
    def parent_display(self) -> str:
        return decode_mailbox_name(self.parent)

    def find(self, relative: str) -> str | None:
        """Raw name of the subfolder ``relative`` (case ignored), or ``None``.

        ``"/"`` is the parent itself.
        """
        if relative == PARENT_ITSELF:
            return self.parent
        wanted = relative.casefold()
        found = [
            raw for name, raw in self.children.items() if name.casefold() == wanted
        ]
        return found[0] if len(found) == 1 else None


def _key(name: str) -> str:
    """'Agents inbox', 'agents-inbox', 'Agents_Inbox' compare equal."""
    return _SEPARATORS.sub("", name).casefold()


def find_filing_folders(list_lines, parent_name: str) -> FilingFolders:
    """The one folder named ``parent_name`` and every selectable folder below it.

    The parent is matched on its last path component, ignoring case, spaces,
    hyphens and underscores, so it is found whether the server keeps it at
    the top level or under INBOX. Zero or several matches raise
    FilingRefused, without naming any other folder of the mailbox. Children
    are keyed by their path relative to the parent with ``/`` between
    components. ``\\Noselect`` folders and folders with a special-use
    attribute are left out. Nothing is created.
    """
    if not parent_name or not _key(parent_name):
        raise FilingRefused("no filing parent folder is configured")
    entries = list(_entries_with_delimiter(list_lines))
    parents = [
        (delimiter, name)
        for _flags, delimiter, name in entries
        if _key(decode_mailbox_name(name.rsplit(delimiter, 1)[-1])) == _key(parent_name)
    ]
    if len(parents) != 1:
        raise FilingRefused(
            f"expected exactly one folder named {parent_name!r}, found {len(parents)}"
        )
    delimiter, parent = parents[0]
    prefix = parent + delimiter
    children = {}
    for flags, child_delimiter, name in entries:
        if not name.startswith(prefix) or child_delimiter != delimiter:
            continue
        if "\\noselect" in flags or _SPECIAL_USE & set(flags):
            continue
        relative = "/".join(
            decode_mailbox_name(part) for part in name[len(prefix) :].split(delimiter)
        )
        children[relative] = name
    return FilingFolders(parent=parent, delimiter=delimiter, children=children)


# EOF
