#!/usr/bin/env python3
# File: src/scitex_notification/_html_part/_file_links.py

"""Clickable links to local files and folders in the HTML part of a message.

A reader on Windows opens a folder with one click when the mail names it as a
link. Three written forms become links (see ``_linkify``):

* a Windows path: ``C:\\Users\\x\\Downloads\\dir\\`` or ``U:/home/x/a.pdf``;
* a UNC path: ``\\\\server\\share\\dir``;
* a ``file://`` URL: ``file:///C:/Users/x/Downloads/dir/``.

A bare path ends at whitespace, at ``< > " ' ` | * ?``, at a full-width bracket
or at ``、。，．；：！？``; trailing ``. , ; : ! ?`` and an unbalanced closing
``) ] }`` are left outside the link. A path that contains spaces or any of those
characters is written between angle brackets: ``<C:\\My Files\\a b.pdf>``.

Nothing else is linked: no relative path, no POSIX path, no other URL scheme.
Every ``href`` this module builds is ``file://`` followed only by
``A-Z a-z 0-9 _ . ~ - / : %``, so path text cannot break out of the attribute.
"""

from __future__ import annotations

import html as _html
import os
import re
from typing import Union
from urllib.parse import quote

__all__ = ["win_path_link"]

_HOST = r"[A-Za-z0-9][A-Za-z0-9._-]*"
_DRIVE_PATH = re.compile(r"[A-Za-z]:[\\/]")
_UNC_PATH = re.compile(rf"(?:\\\\|//)({_HOST})[\\/]+([^\\/].*)")
_FILE_URL = re.compile(rf"file://(?:{_HOST})?/")
_SLASHES = re.compile(r"[\\/]+")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")

#: One character of a bare (undelimited) path or ``file://`` URL.
_BARE = r"[^\s<>\"'`|*?（）「」『』【】〔〕［］｛｝〈〉《》、。，．；：！？]"
_TOKEN = re.compile(
    # <...>: the explicit form, for paths with spaces or bracket characters.
    r"<(?P<angle>(?:[A-Za-z]:[\\/]|\\\\|//|file://)(?:[^<>]*[^<>\s])?)>"
    r"|(?P<web>https?://[^\s<>\"']+)"
    rf"|(?P<file>(?<![A-Za-z0-9])file://{_BARE}+)"
    rf"|(?P<path>(?<![A-Za-z0-9])[A-Za-z]:[\\/]{_BARE}*"
    rf"|(?<![\\A-Za-z0-9])\\\\{_HOST}\\{_BARE}+)"
)
_OPENING = {")": "(", "]": "[", "}": "{"}


def win_path_link(path: Union[str, "os.PathLike[str]"]) -> str:
    r"""Return the ``file://`` URL of an absolute Windows path.

    ``C:\Users\x\My Files\報告.pdf`` -> ``file:///C:/Users/x/My%20Files/%E5%A0%B1%E5%91%8A.pdf``
    and ``\\server\share\dir`` -> ``file://server/share/dir``. Forward and back
    slashes are both accepted and repeated separators collapse to one. Spaces,
    non-ASCII characters (as UTF-8) and every reserved character are
    percent-encoded; a trailing separator (a folder) is kept.

    Raises ``ValueError`` for anything that is not a drive-letter path or a UNC
    path with a share (relative paths, POSIX paths, URLs, control characters).
    """
    text = os.fspath(path)
    if not isinstance(text, str) or _CONTROL.search(text):
        raise ValueError(f"not a Windows path: {path!r}")
    if _DRIVE_PATH.match(text):
        rest = quote(_SLASHES.sub("/", text[2:]), safe="/")
        return f"file:///{text[0]}:{rest}"
    unc = _UNC_PATH.fullmatch(text)
    if unc:
        rest = quote(_SLASHES.sub("/", unc.group(2)), safe="/")
        return f"file://{unc.group(1)}/{rest}"
    raise ValueError(
        f"not an absolute Windows path (C:\\... or \\\\server\\share\\...): {path!r}"
    )


def _href(target: str) -> str:
    """``file://`` href of a path or ``file://`` URL as written in a message."""
    if target.startswith("file://"):
        if not _FILE_URL.match(target) or _CONTROL.search(target):
            raise ValueError(f"not a file URL: {target!r}")
        # Keep the author's own %XX escapes; encode everything else.
        return "file://" + quote(target[7:].replace("\\", "/"), safe="/:%")
    return win_path_link(target)


def _trim(token: str) -> str:
    """Drop sentence punctuation and unbalanced closing brackets from the end."""
    while token:
        last = token[-1]
        if last in ".,;:!?":
            token = token[:-1]
        elif last in _OPENING and token.count(last) > token.count(_OPENING[last]):
            token = token[:-1]
        else:
            break
    return token


def _linkify(text: str) -> str:
    """Escape ``text`` for HTML; link http(s) URLs and local file paths."""
    out: list[str] = []
    position = 0
    for match in _TOKEN.finditer(text):
        kind = match.lastgroup
        start = match.start(kind)
        shown = match.group(kind)
        if kind in ("file", "path"):
            shown = _trim(shown)
        try:
            href = shown if kind == "web" else _href(shown)
        except ValueError:
            continue  # stays plain text
        out.append(_html.escape(text[position:start], quote=True))
        out.append(
            f'<a href="{_html.escape(href, quote=True)}">'
            f"{_html.escape(shown, quote=True)}</a>"
        )
        position = start + len(shown)
    out.append(_html.escape(text[position:], quote=True))
    return "".join(out)


# EOF
