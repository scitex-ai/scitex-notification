#!/usr/bin/env python3
# File: src/scitex_notification/_html_part/_notice_html.py

"""HTML alternative of a valid ``notice``: same structure, real headings and lists."""

from __future__ import annotations

import html as _html

from .._notice import NOTICE_SECTIONS, _parse_notice
from ._file_links import _linkify as _inline


def _item_html(item) -> str:
    """One DONE/RUNNING bullet, with its steps or sub-bullets as a nested list."""
    children = getattr(item, "children", None)
    if not children:
        return f"<li>{_inline(item)}</li>"
    tag = "ol" if item.ordered else "ul"
    nested = "".join(f"<li>{_inline(child)}</li>" for child in children)
    return (
        f"<li>{_inline(item)}"
        f'<{tag} style="margin: 0.3em 0 0.5em; padding-left: 1.8em;">{nested}</{tag}>'
        "</li>"
    )


def _notice_html(subject: str, body: str) -> str:
    notice, _ = _parse_notice(subject, body, None)
    out = [
        "<!DOCTYPE html>",
        '<html><head><meta charset="utf-8">'
        f"<title>{_html.escape(subject)}</title></head>",
        '<body style="font-family: sans-serif; font-size: 14px; line-height: 1.5;">',
    ]
    for index, items in notice.sections:
        out.append(
            '<h3 style="margin: 1.2em 0 0.4em; border-bottom: 1px solid #999;">'
            f"{_html.escape(NOTICE_SECTIONS[index])}</h3>"
        )
        if index == 0:
            out.append("<ol>")
            for question in items:
                options = "".join(
                    f"<li><b>{letter})</b> {_inline(text)}</li>"
                    for letter, text in question.options
                )
                reply = question.reply or ("", "")
                out.append(
                    f'<li value="{question.number}" style="margin-bottom: 0.8em;">'
                    f"{_inline(question.text)}"
                    f'<ul style="list-style: none; padding-left: 1em;">{options}</ul>'
                    f"recommend: <b>{_html.escape(question.recommend or '')}</b>"
                    f" &nbsp; reply: {_inline(f'`{reply[0]} {reply[1]}`')}"
                    "</li>"
                )
            out.append("</ol>")
        else:
            out.append("<ul>")
            out += [_item_html(item) for item in items]
            out.append("</ul>")
    out += [
        "<hr>",
        f'<p style="color: #666; font-size: 12px;">{_inline(notice.footer or "")}</p>',
        "</body></html>",
    ]
    return "\n".join(out) + "\n"

# EOF
