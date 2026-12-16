#!/usr/bin/env python3
# File: src/scitex_notification/_html_part/_path_advice.py

"""Advice about a valid notice: things that are allowed but serve the reader badly.

A warning never rejects a message. :func:`notice_warnings` returns the advice
as text; the ``notice`` validator also emits each entry as a
:class:`NoticeWarning`, so a sender sees it on stderr.

Two checks:

- a relative path. Only an absolute path becomes a link in the HTML part
  (:mod:`._file_links`); a path written relative to an earlier line
  (``03_programs\\x\\a.pdf``) reaches the reader as plain text he cannot click.
- a long DONE/RUNNING line (wider than ``NOTICE_SOFT_LINE_WIDTH`` columns). On
  a phone it wraps into a block in which topics run together; one short
  headline per topic with the details as sub-items reads better.
"""

from __future__ import annotations

import re

from .._notice_items import NOTICE_SOFT_LINE_WIDTH, _long_item_lines

__all__ = ["NoticeWarning", "notice_warnings"]

RELATIVE_PATH_HINT = "write the full path so it becomes a link"
LONG_LINE_HINT = "one short headline per topic, details as sub-items"


class NoticeWarning(UserWarning):
    """A valid notice could serve its reader better."""


#: ``<...>``: the explicit path form; never a relative path worth a warning.
_ANGLE = re.compile(r"<[^<>]*>")
#: A backtick span holding a command (it has whitespace); its paths are left alone.
_COMMAND = re.compile(r"`[^`\r\n]*\s[^`\r\n]*`")
#: A run of characters that can belong to one written path.
_RUN = re.compile(r"[^\s<>\"'`|*?（）「」『』【】〔〕［］｛｝〈〉《》、。，．；！？]+")
_ROOTED = re.compile(r"[A-Za-z]:[\\/]|://|^\\\\|^/|^~[\\/]|[\\/]{2}")
_LEADING = "([{=:,;"
_TRAILING = ".,;:!?)]}"
_SEPARATOR = re.compile(r"[\\/]")
_NUMBER = re.compile(r"[0-9.,+-]*")


def _relative_paths(line: str) -> list[str]:
    """Relative paths with at least two separators written in ``line``."""
    found = []
    text = _COMMAND.sub(" ", _ANGLE.sub(" ", line))
    for match in _RUN.finditer(text):
        run = match.group(0).lstrip(_LEADING)
        # "--out=a/b/c": judge what follows the last "=".
        run = run.rsplit("=", 1)[-1].rstrip(_TRAILING)
        if not run or _ROOTED.search(run):
            continue
        segments = [part for part in _SEPARATOR.split(run) if part]
        if len(_SEPARATOR.findall(run)) < 2 or len(segments) < 2:
            continue
        if all(_NUMBER.fullmatch(part) for part in segments):
            continue  # a date or a fraction: 2026/12/06
        found.append(run)
    return found


def notice_warnings(body: str) -> list[str]:
    """Advice for a notice body, one entry per finding; empty when there is none."""
    advice = []
    for number, line in enumerate((body or "").splitlines(), 1):
        for path in _relative_paths(line):
            advice.append(
                f"line {number}: {path!r} looks like a relative path; "
                f"{RELATIVE_PATH_HINT}"
            )
    for number, width in _long_item_lines(body):
        advice.append(
            f"line {number} is {width} columns wide (over {NOTICE_SOFT_LINE_WIDTH}); "
            f"{LONG_LINE_HINT}"
        )
    return advice


# EOF
