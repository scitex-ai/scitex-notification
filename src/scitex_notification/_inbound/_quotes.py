#!/usr/bin/env python3
"""Tell the lines a writer wrote from the old mail he answers.

Rule: never lose a line of his. A line counts as the head of a quote ("On ...
wrote:") only on clear signs; in doubt it is shown.
"""

from __future__ import annotations

import re
from itertools import takewhile

#: The quoted line above an answer is shortened to this many characters.
MAX_QUOTED_CHARS = 100

_FORWARD = re.compile(
    r"^(-{2,}\s*(Forwarded message|転送メッセージ)"
    r"|Begin forwarded message\s*:|転送されたメッセージ\s*[:：]?)",
    re.I,
)
_ORIGINAL = re.compile(r"^-{2,}\s*(Original Message|元のメッセージ)", re.I)
_RULE = re.compile(r"^_{10,}$")  # Outlook draws one above its From: block
_FIELD = re.compile(
    r"^\*{0,2}(From|Sent|Date|To|Cc|Subject|差出人|送信日時|日時|日付|宛先|件名)\*{0,2}\s*[:：]",
    re.I,
)
_FROM = re.compile(r"^\*{0,2}(From|差出人)\b", re.I)
_SENT = re.compile(r"^\*{0,2}(Sent|Date|送信日時|日付)\b", re.I)
# "日時:" is also an everyday word (a meeting), so it needs more signs of a mail.
_WHEN = re.compile(r"^\*{0,2}日時\b")
_SUBJECT = re.compile(r"^\*{0,2}(Subject|件名)\b", re.I)
_TO = re.compile(r"^\*{0,2}(To|宛先)\b", re.I)
_DATED = re.compile(r"^(On\b|\d{4}[年/-]\s*\d{1,2}[月/-]\s*\d{1,2})")
_WROTE = re.compile(r"(\bwrote|のメッセージ|のメール|が書きました)\s*[:：]?$", re.I)
_ADDRESS = re.compile(r"<[^<>\s]+@[^<>\s]+>")


def _is_quoted(line: str) -> bool:
    return line.lstrip().startswith(">")


def _next_text(lines: list[str], index: int) -> int:
    """The index of the next line that is not blank, or ``len(lines)``."""
    while index < len(lines) and not lines[index].strip():
        index += 1
    return index


def _attribution_end(lines: list[str], start: int, mailbox: str | None) -> int | None:
    """The index after "On ... wrote:" and its kin at ``start``, or None.

    It may be wrapped over three lines. With weak signs only (an address, or
    "wrote" without a date) quoted lines must follow, for the writer may have
    written the line himself.
    """
    joined = ""
    for index in range(start, min(start + 3, len(lines))):
        line = lines[index].strip()
        if not line or _is_quoted(line) or (joined and _DATED.match(line)):
            return None
        joined = f"{joined} {line}".strip()
        dated, wrote = _DATED.match(joined), _WROTE.search(joined)
        ours = mailbox and mailbox.lower() in joined.lower()
        address = ours or _ADDRESS.search(joined)
        colon = line.endswith((":", "："))
        if colon and (ours or (dated and (wrote or address))):
            return index + 1
        if (colon and address) or (wrote and (dated or index == start)):
            following = _next_text(lines, index + 1)
            if following < len(lines) and _is_quoted(lines[following]):
                return index + 1
        if not dated:
            return None
    return None


def _is_full_head(lines: list[str], index: int) -> bool:
    """Do From, a date, Subject and To stand here, directly below one another?

    A date first counts only when it is the only one: with a second date below, it
    may be the writer's own line above the head, and it is shown.
    """
    head = [x.strip() for x in lines[index : index + 7]]
    head = list(takewhile(_FIELD.match, head))
    dates = [i for i, x in enumerate(head) if _SENT.match(x) or _WHEN.match(x)]
    if not dates or (dates[0] == 0 and len(dates) > 1):
        return False
    return all(any(map(sign.match, head)) for sign in (_FROM, _SUBJECT, _TO))


def _is_block_head(lines: list[str], index: int) -> bool:
    """Does an old mail without ``>`` marks begin here (Outlook, a forward)?"""
    line = lines[index].strip()
    if _FORWARD.match(line) or _ORIGINAL.match(line):
        return True
    if _RULE.match(line):
        after = _next_text(lines, index + 1)
        if after == len(lines) or not _FIELD.match(lines[after].strip()):
            return False
        return not _WHEN.match(lines[after].strip()) or _is_full_head(lines, after)
    if not _FIELD.match(line):
        return False
    if _SENT.match(line) or _WHEN.match(line):
        return _is_full_head(lines, index)
    if not _FROM.match(line):
        return False
    fields = [x.strip() for x in lines[index : index + 5] if _FIELD.match(x.strip())]
    if any(map(_SENT.match, fields)):
        return True
    return _is_full_head(lines, index)


def _old_lines(
    lines: list[str], index: int, mailbox: str | None
) -> tuple[int, bool, int] | None:
    """(where the old text begins, is it marked with ``>``, its lines), or None."""
    end = _attribution_end(lines, index, mailbox)
    if end is not None:
        begin = _next_text(lines, end)
        rest = [x for x in lines[begin:] if x.strip()]
        return begin, any(map(_is_quoted, rest)), len(rest)
    if not _is_block_head(lines, index):
        return None
    begin = index + 1
    while begin < len(lines) and (
        not lines[begin].strip() or _FIELD.match(lines[begin].strip())
    ):
        begin += 1
    rest = [x for x in lines[begin:] if x.strip()]
    # A forwarded mail may hold a password: it is never shown, marked or not.
    marked = bool(rest) and _is_quoted(rest[0])
    return begin, marked and not _FORWARD.match(lines[index].strip()), len(rest)


class _Quote:
    """The quoted lines since the last answer; ``last`` is the one to show."""

    def __init__(self):
        self.last, self.depth, self.goes_on, self.forwarded = "", 0, False, False

    def add(self, line: str) -> None:
        marks = re.match(r"[>\s]*", line).group()
        depth, words = marks.count(">"), line[len(marks) :]
        if not words:
            self.goes_on = False
            return
        # format=flowed: a line that ends with a space goes on in the next one.
        joined = self.goes_on and depth == self.depth
        self.last = self.last + words if joined else words
        self.depth, self.goes_on = depth, words.endswith(" ")
        self.forwarded = self.forwarded or bool(_FORWARD.match(words))

    def shown(self) -> str:
        text = " ".join(self.last.split())
        if len(text) > MAX_QUOTED_CHARS:
            text = text[: MAX_QUOTED_CHARS - 1].rstrip() + "…"
        return "> " + text


def own_lines(lines: list[str], mailbox: str | None = None) -> tuple[list[str], int]:
    """(the writer's lines, each answer below the line it answers; lines not shown).

    The number counts the old lines without ``>`` marks below a head: his own
    could be among them, so the caller has to say that they were dropped.
    """
    kept: list[str] = []
    quote, in_signature = _Quote(), False
    index = 0
    while index < len(lines):
        line = lines[index]
        if _is_quoted(line):
            quote.add(line)
            in_signature = False
            index += 1
            continue
        quote.goes_on = False
        old = _old_lines(lines, index, mailbox)
        if old is not None:
            index, marked, count = old
            if not marked:
                return kept, count
            in_signature = False
            continue
        index += 1
        in_signature = in_signature or line == "-- "
        if in_signature or (quote.last and not line.strip()):
            continue
        if quote.last:
            while kept and not kept[-1]:
                kept.pop()
            if not quote.forwarded:
                kept.append(quote.shown())
            quote.last = ""
        kept.append(line.rstrip())
    return kept, 0


# EOF
