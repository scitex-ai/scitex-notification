#!/usr/bin/env python3
# File: src/scitex_notification/_html_part/_inline_code.py

"""Inline code in the HTML part: text between backticks becomes ``<code>``.

``_inline`` turns `` `scitex-notification --help` `` into a monospace
``<code>`` element with a light background. A short span does not wrap; one
longer than ``CODE_NOWRAP_MAX_CHARS`` may wrap anywhere, so a long command
never forces a narrow screen to scroll sideways. ``_sub_item`` renders a
sub-item that is nothing but one code span as a ``<pre>`` block.

A span is one backtick, at least one character that is not a backtick, and one
backtick, all on one line; a lone backtick stays text. The backticks are
dropped in the HTML part only; the plain-text part keeps them. Text inside and
outside a span goes through the same escaping and link building
(:func:`._file_links._linkify`), so nothing written in a notice reaches the
page as markup.
"""

from __future__ import annotations

import re

from ._file_links import _linkify

#: Longest code span kept on one line (``white-space: nowrap``).
CODE_NOWRAP_MAX_CHARS = 32

_SPAN = re.compile(r"`([^`\r\n]+)`")
_FACE = (
    "font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; "
    "font-size: 13px; background: #f0f1f3; border-radius: 3px;"
)
_SHORT = f"{_FACE} padding: 1px 4px; white-space: nowrap;"
_LONG = f"{_FACE} padding: 1px 4px; white-space: pre-wrap; overflow-wrap: anywhere;"
_BLOCK = (
    f"{_FACE} margin: 0.2em 0; padding: 6px 8px; "
    "white-space: pre-wrap; overflow-wrap: anywhere;"
)


def _inline(text: str) -> str:
    """Escape ``text`` for HTML; link URLs and paths; backtick spans -> ``<code>``."""
    out: list[str] = []
    position = 0
    for match in _SPAN.finditer(text):
        code = match.group(1)
        style = _SHORT if len(code) <= CODE_NOWRAP_MAX_CHARS else _LONG
        out.append(_linkify(text[position : match.start()]))
        out.append(f'<code style="{style}">{_linkify(code)}</code>')
        position = match.end()
    out.append(_linkify(text[position:]))
    return "".join(out)


def _sub_item(text: str) -> str:
    """HTML of one sub-item: a ``<pre>`` block when it is a single code span."""
    whole = _SPAN.fullmatch(text.strip())
    if whole:
        return f'<pre style="{_BLOCK}">{_linkify(whole.group(1))}</pre>'
    return _inline(text)


# EOF
