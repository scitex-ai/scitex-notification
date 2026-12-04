#!/usr/bin/env python3
"""LIST and STATUS responses -> folder records (pure parsing)."""

from __future__ import annotations

import re

from .._imap_archiver._trash import decode_mailbox_name

_LIST_LINE = re.compile(
    rb'^\s*\((?P<flags>[^)]*)\)\s+(?P<delim>"(?:[^"\\]|\\.)*"|NIL)\s*(?P<name>.*)$',
    re.S,
)
SPECIAL_USE = (
    "\\All",
    "\\Archive",
    "\\Drafts",
    "\\Flagged",
    "\\Junk",
    "\\Sent",
    "\\Trash",
)


def parse_list_response(lines) -> list[dict]:
    """imaplib LIST data -> [{name (wire), display, delimiter, flags, special_use, selectable}]."""
    out = []
    for item in lines or []:
        if item is None:
            continue
        literal = None
        if isinstance(
            item, tuple
        ):  # name sent as a literal: (b'(..) "/" {5}', b'Trash')
            item, literal = item[0], item[1]
        match = _LIST_LINE.match(bytes(item))
        if not match:
            continue
        flags = [f.decode("ascii", "replace") for f in match.group("flags").split()]
        delim = match.group("delim").decode("ascii", "replace")
        delim = None if delim.upper() == "NIL" else delim[1:-1].replace("\\\\", "\\")
        if literal is not None:
            raw = bytes(literal)
        else:
            raw = match.group("name").strip()
            if len(raw) >= 2 and raw[:1] == raw[-1:] == b'"':
                raw = re.sub(rb"\\(.)", rb"\1", raw[1:-1])
        name = raw.decode("utf-8", "replace")
        lower = {f.lower() for f in flags}
        out.append(
            {
                "name": name,
                "display": decode_mailbox_name(name),
                "delimiter": delim,
                "flags": flags,
                "special_use": [s for s in SPECIAL_USE if s.lower() in lower],
                "selectable": not ({"\\noselect", "\\nonexistent"} & lower),
            }
        )
    return out


_STATUS = re.compile(rb"\(([^()]*)\)\s*$")


def parse_status_response(data) -> dict:
    """b'"INBOX" (MESSAGES 12 UNSEEN 3)' -> {'messages': 12, 'unseen': 3}."""
    for item in data or []:
        if isinstance(item, tuple):
            item = item[0] + b" " + item[1]
        match = _STATUS.search(bytes(item or b""))
        if match:
            words = match.group(1).split()
            return {
                words[i].decode().lower(): int(words[i + 1])
                for i in range(0, len(words) - 1, 2)
                if words[i + 1].isdigit()
            }
    return {}


# EOF
