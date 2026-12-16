#!/usr/bin/env python3
# File: src/scitex_notification/_html_part/_notice_html.py

"""HTML alternative of a valid ``notice``: same structure, real headings and lists.

Laid out for a phone: each DONE/RUNNING item (topic) is spaced apart from the
next; a topic with sub-items shows its headline in bold and its sub-items
indented, smaller and in a softer colour, under a thin left rule.
"""

from __future__ import annotations

import html as _html

from .._notice import NOTICE_SECTIONS, _parse_notice
from ._inline_code import _inline, _sub_item

_TOPIC_LIST = "margin: 0; padding-left: 1.2em;"
_TOPIC = "margin: 0 0 0.9em;"
_HEADLINE = "font-weight: bold;"
_SUB_LIST = (
    "margin: 0.3em 0 0; padding-left: 1.3em; border-left: 2px solid #d0d4da; "
    "font-size: 13px; line-height: 1.45; color: #333;"
)
_SUB = "margin: 0.15em 0;"


def _item_html(item) -> str:
    """One DONE/RUNNING item: its text, then its sub-items as a nested list."""
    if not item.sub:
        return f'<li style="{_TOPIC}">{_inline(item.text)}</li>'
    tag = "ol" if item.ordered else "ul"
    sub = "".join(f'<li style="{_SUB}">{_sub_item(text)}</li>' for text in item.sub)
    return (
        f'<li style="{_TOPIC}"><span style="{_HEADLINE}">{_inline(item.text)}</span>'
        f'<{tag} style="{_SUB_LIST}">{sub}</{tag}></li>'
    )


def _notice_html(subject: str, body: str) -> str:
    notice, _ = _parse_notice(subject, body, None)
    out = [
        "<!DOCTYPE html>",
        '<html><head><meta charset="utf-8">'
        f"<title>{_html.escape(subject)}</title></head>",
        '<body style="font-family: sans-serif; font-size: 15px; line-height: 1.5;">',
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
                    f" &nbsp; reply: <code>{reply[0]} {_html.escape(reply[1])}</code>"
                    "</li>"
                )
            out.append("</ol>")
        else:
            out.append(f'<ul style="{_TOPIC_LIST}">')
            out += [_item_html(item) for item in items]
            out.append("</ul>")
    out += [
        "<hr>",
        f'<p style="color: #666; font-size: 12px;">{_inline(notice.footer or "")}</p>',
        "</body></html>",
    ]
    return "\n".join(out) + "\n"


# EOF
