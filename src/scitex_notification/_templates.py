#!/usr/bin/env python3
# File: src/scitex_notification/_templates.py

"""Message templates: render structured data into a subject/body and validate it.

A template is a pair of callables registered under a name:

* ``render(data: dict) -> (subject, body)``
* ``validate(subject, body, **context)`` — raises :class:`MessageFormatError`
  listing every violation, returns ``None`` when the message is well formed.

:func:`render_template` always validates what it renders, so a template can
never produce a message its own validator rejects. :func:`validate_message`
checks an already-written subject/body (for callers that compose by hand).

A template may also register ``html(subject, body) -> str``, which turns a
valid plain-text message into an HTML alternative part with the same
structure (:func:`render_message_html`).

Built-in template ``notice`` — a short notice a person can act on at a glance::

    Subject: [SciTeX][<agent>] <KIND>: <title>      KIND: one of NOTICE_KINDS

    ■ NEEDS YOU
    1. <question, one line>
       A) <option>
       B) <option>
       -> recommend: A
       reply: "1 A"

    2. <question>
       ...

    ■ DONE
      - <outcome, one line, with link>
        - <sub-item, one line>
      - <outcome with steps>
        1. <step, one line>
        2. <step>

    ■ RUNNING (no action needed)
      - <item>

    ────────────────────────────────────────
    agent: <name> | host: <host> | card/PR: <ids>

KIND (``NOTICE_KINDS``, most urgent first, so a subject line can be triaged
at a glance):

* ``NEEDS-YOU`` — a decision; the body has a NEEDS YOU section of numbered
  questions (the only KIND that may carry one).
* ``AWAITING-OPERATOR`` — the agent finished its part and is blocked on an
  operator action (send a prepared email, sign, review); no question.
* ``STOPPED`` — the agent stopped (blocked, idle, session end).
* ``AWAITING-CLIENT`` — blocked on a reply from an external party (client,
  institution); no operator action needed.
* ``DONE`` — finished work, for the record.
* ``FYI`` — information only.

Sections appear in that order and empty ones are omitted. A blank line
separates sections, questions and the footer rule; nothing else is blank.

A DONE or RUNNING item may carry one level of sub-items directly under it,
indented four spaces: all ``- `` (unordered) or all ``1. ``, ``2. `` ...
(ordered). In structured data such an item is a mapping ``{"text": ...,
"sub": [...], "ordered": bool}`` instead of a string; a string item starting
with two spaces is a sub-item of the item before it. An item and each of its
sub-items are one content line each toward ``NOTICE_MAX_LINES``
(:mod:`scitex_notification._notice_items`).

Text between backticks is code: the plain text keeps the backticks and the
HTML part shows a ``<code>`` element; a sub-item that is one code span becomes
a ``<pre>`` block (:mod:`scitex_notification._html_part._inline_code`).
"""

from __future__ import annotations

from ._html_part import _notice_html
from ._notice import (
    NOTICE_KINDS,
    NOTICE_MAX_LINE_CHARS,
    NOTICE_MAX_LINES,
    NOTICE_RULE,
    NOTICE_SECTION_MARK,
    NOTICE_SECTIONS,
    _render_notice,
    _validate_notice,
)
from ._template_registry import (
    MessageFormatError,
    list_templates,
    load_message_data,
    register_template,
    render_message_html,
    render_template,
    validate_message,
)

__all__ = [
    "MessageFormatError",
    "NOTICE_KINDS",
    "NOTICE_MAX_LINES",
    "NOTICE_MAX_LINE_CHARS",
    "NOTICE_RULE",
    "NOTICE_SECTIONS",
    "NOTICE_SECTION_MARK",
    "list_templates",
    "load_message_data",
    "register_template",
    "render_message_html",
    "render_template",
    "validate_message",
]

register_template("notice", _render_notice, _validate_notice, html=_notice_html)

# EOF
