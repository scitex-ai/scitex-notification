#!/usr/bin/env python3
# File: src/scitex_notification/_notice_items.py

"""Items of a notice's DONE and RUNNING sections, with one level of sub-items.

Plain-text layout (the indent is exact)::

      - <item, one line>
        - <sub-item, one line>          unordered: four spaces, dash, space
      - <item, one line>
        1. <step, one line>             ordered: four spaces, "N. ", from 1
        2. <step>

Structured data (``render_template("notice", data)``): an item is a string, or
a mapping ``{"text": ..., "sub": [...], "ordered": bool}`` (``items`` is
accepted as another name for ``sub``). A string item that
starts with two spaces is a sub-item of the item before it (the convention
used before nested items existed); when every such line of one item is
numbered ``1)``/``1.`` in sequence the list is ordered, otherwise a leading
``-``/``*``/``•`` marker is dropped.

Topics: in a section where any item has sub-items, the renderer puts one blank
line between items, so each topic stands apart; the validator accepts one blank
line before an item (never before a sub-item or the first item).

Counting: an item and each of its sub-items are one content line each toward
``NOTICE_MAX_LINES``, and each is subject to ``NOTICE_MAX_LINE_CHARS`` with its
indent. Sub-items do not nest further. A DONE/RUNNING line wider than
``NOTICE_SOFT_LINE_WIDTH`` columns is valid but draws advice
(:func:`_long_item_lines`): one short headline per topic, details as sub-items.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Mapping

_BULLET = re.compile(r"^ {2}- (\S.*)$")
_SUB_BULLET = re.compile(r"^ {4}- (\S.*)$")
_SUB_STEP = re.compile(r"^ {4}(\d+)\. (\S.*)$")
# Sub-item markers of the pre-nesting convention ("  1) step", "  - detail").
_LEGACY_STEP = re.compile(r"^(\d+)[.)]\s+(\S.*)$")
_LEGACY_MARK = re.compile(r"^[-*•]\s+(?=\S)")
_ITEM_KEYS = ("text", "sub", "items", "ordered")
#: Widest DONE/RUNNING line (display columns, wide characters count two) that
#: draws no advice; about two lines on a phone.
NOTICE_SOFT_LINE_WIDTH = 80


@dataclass
class _Item:
    """One DONE/RUNNING item and its sub-items."""

    text: str
    sub: list = field(default_factory=list)  # [str]
    ordered: bool = False


def _one_line(value: Any, where: str, problems: list[str]) -> str:
    text = "" if value is None else str(value)
    if not text.strip():
        problems.append(f"{where} is empty")
    elif "\n" in text or "\r" in text:
        problems.append(f"{where} must be a single line")
    return " ".join(text.split())


def _mapping_item(raw: Mapping[str, Any], where: str, problems: list[str]) -> _Item:
    unknown = sorted(str(key) for key in raw if key not in _ITEM_KEYS)
    if unknown:
        problems.append(
            f"{where} has unknown key(s) {', '.join(unknown)}; "
            f"an item mapping takes {', '.join(_ITEM_KEYS)}"
        )
    ordered = raw.get("ordered", False)
    if not isinstance(ordered, bool):
        problems.append(f"{where}.ordered must be true or false")
        ordered = False
    item = _Item(_one_line(raw.get("text"), f"{where}.text", problems), [], ordered)
    key = "items" if "items" in raw else "sub"
    if "items" in raw and "sub" in raw:
        problems.append(f"{where} has both sub and items; use one of them")
    sub = raw.get(key) or []
    if isinstance(sub, str):
        sub = [sub]
    if not isinstance(sub, (list, tuple)):
        problems.append(f"{where}.{key} must be a list of one-line strings")
        return item
    for number, entry in enumerate(sub):
        if isinstance(entry, (Mapping, list, tuple)):
            problems.append(
                f"{where}.{key}[{number}] must be a one-line string "
                "(sub-items do not nest further)"
            )
            continue
        item.sub.append(_one_line(entry, f"{where}.{key}[{number}]", problems))
    return item


def _attach_legacy(item: _Item, lines: list[str]) -> None:
    """Add the indented lines that followed ``item`` as its sub-items."""
    if not lines:
        return
    steps = [_LEGACY_STEP.match(line) for line in lines]
    numbered = all(steps) and [int(m.group(1)) for m in steps] == list(
        range(1, len(lines) + 1)
    )
    if numbered and not item.sub:
        item.ordered = True
        item.sub = [match.group(2) for match in steps]
    else:
        item.sub += [_LEGACY_MARK.sub("", line) for line in lines]


def _normalize_items(items: Any, key: str, problems: list[str]) -> list[_Item]:
    """Structured ``done``/``running`` data as a list of :class:`_Item`."""
    if isinstance(items, (str, Mapping)):
        items = [items]
    if not isinstance(items, (list, tuple)):
        problems.append(f"{key} must be a list of items")
        return []
    result: list[_Item] = []
    legacy: list[str] = []  # indented lines waiting for the item before them
    for number, raw in enumerate(items):
        where = f"{key}[{number}]"
        if isinstance(raw, Mapping):
            if result:
                _attach_legacy(result[-1], legacy)
            legacy = []
            result.append(_mapping_item(raw, where, problems))
            continue
        text = _one_line(raw, where, problems)
        if isinstance(raw, str) and raw.startswith("  ") and result and text:
            legacy.append(text)
            continue
        if result:
            _attach_legacy(result[-1], legacy)
        legacy = []
        result.append(_Item(text))
    if result:
        _attach_legacy(result[-1], legacy)
    return result


def _item_lines(item: _Item) -> list[str]:
    """The plain-text lines of one item: its bullet, then its sub-items."""
    lines = [f"  - {item.text}"]
    for number, text in enumerate(item.sub, 1):
        marker = f"{number}." if item.ordered else "-"
        lines.append(f"    {marker} {text}")
    return lines


def _section_lines(items: list[_Item]) -> list[str]:
    """The plain-text lines of one DONE/RUNNING section, without its header.

    When any item has sub-items, one blank line separates the items so each
    topic stands apart; a flat list stays one line per item, as before.
    """
    spaced = any(item.sub for item in items)
    lines: list[str] = []
    for item in items:
        if spaced and lines:
            lines.append("")
        lines += _item_lines(item)
    return lines


def _display_width(text: str) -> int:
    """Columns ``text`` takes: wide and full-width characters count two."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def _long_item_lines(body: str) -> list[tuple[int, int]]:
    """``(line number, width)`` of DONE/RUNNING lines wider than the soft limit."""
    found = []
    for number, line in enumerate((body or "").splitlines(), 1):
        match = _BULLET.match(line) or _SUB_BULLET.match(line) or _SUB_STEP.match(line)
        if not match:
            continue
        width = _display_width(match.group(match.lastindex))
        if width > NOTICE_SOFT_LINE_WIDTH:
            found.append((number, width))
    return found


def _bullet_line(
    line: str, blank_before: bool, section: str, items: list, problems: list[str]
) -> None:
    """One line inside DONE or RUNNING: an item, or a sub-item of the last one.

    One blank line may separate two items (topics); none may precede a
    sub-item or the first item of a section.
    """
    bullet = _BULLET.match(line)
    if blank_before and not (bullet and items):
        problems.append(f"no blank line before a sub-item or first item ({line!r})")
    if bullet:
        items.append(_Item(bullet.group(1)))
        return
    step, sub = _SUB_STEP.match(line), _SUB_BULLET.match(line)
    if not (step or sub):
        problems.append(
            f"{section} item {line!r} must be one '  - ' line (two spaces, dash, "
            "space) or a sub-item under it ('    - ' or '    1. ', four spaces)"
        )
        return
    if not items:
        problems.append(f"{section} sub-item {line!r} has no item above it")
        return
    parent = items[-1]
    if parent.sub and parent.ordered != bool(step):
        problems.append(
            f"{section} sub-items of {parent.text!r} mix '-' and numbered lines; "
            "use one form per item"
        )
    if step:
        expected = len(parent.sub) + 1
        if parent.ordered or not parent.sub:
            parent.ordered = True
            if int(step.group(1)) != expected:
                problems.append(
                    f"{section} step {line.strip()!r} should be numbered {expected}"
                )
        parent.sub.append(step.group(2))
    else:
        parent.sub.append(sub.group(1))


# EOF
