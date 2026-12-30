#!/usr/bin/env python3
"""Tell the lines a writer wrote from the old mail he answers.

Rule: never lose a line of his. Only what the mail itself marks as old is left
out, and it is counted: lines with ``>`` and a forwarded mail (it may hold a
password). The line that introduces a quote is shown in brackets, not left out, for
no form tells it from a sentence of his with a date and an address. His signature is shown: a P.S. may stand
below it. Where only a head such as
"From: / Date: / To:" hints at an old mail, nothing is left out: the text is shown
whole, with BORDER above that head. So the search for a head may be generous: a
wrong hit costs one extra line, never his words.
"""

from __future__ import annotations

import re
from itertools import takewhile

#: The quoted line above an answer is shortened to this many characters.
MAX_QUOTED_CHARS = 100

#: Stands above the first line that may belong to an old mail; all below is shown.
#: Mail delivery splits a reply at "[border uncertain:": do not change that part.
BORDER = "[border uncertain: an old mail may begin here; nothing below was left out]"

#: Around the line that introduces a quote ("On ... wrote:"); delivery knows this too.
ABOVE = "[above the quote: {}]"

#: A line of the mail that looks like one of the lines this package adds.
_POSES = re.compile(
    r"^\s*\[(border uncertain|\d+ lines? marked as quoted|a forwarded mail was not|above the quote)",
    re.I,
)

#: The line of a forward alone, as mail programs write it.
_FORWARD = re.compile(
    r"^(-{2,}\s*(Forwarded message|転送メッセージ)\s*[:：]?[-\s]*"
    r"|Begin forwarded message\s*:|転送されたメッセージ\s*[:：]?)$",
    re.I,
)
#: The same words with more on the line: a forward, or the writer's own heading.
_FORWARD_WORDS = re.compile(
    r"^(-{2,}\s*(Forwarded message|転送メッセージ)"
    r"|Begin forwarded message\s*:|転送されたメッセージ\s*[:：])",
    re.I,
)
_ORIGINAL = re.compile(r"^-{2,}\s*(Original Message|元のメッセージ)", re.I)
_RULE = re.compile(r"^_{10,}$")  # Outlook draws one above its From: block
_FIELD = re.compile(
    r"^\*{0,2}(From|Sent|Date|To|Cc|Subject|差出人|送信日時|日時|日付|宛先|件名)\*{0,2}\s*[:：]",
    re.I,
)
_KINDS = (
    re.compile(r"^\*{0,2}(From|差出人)\b", re.I),
    re.compile(r"^\*{0,2}(Sent|Date|送信日時|日時|日付)\b", re.I),
    re.compile(r"^\*{0,2}(To|宛先)\b", re.I),
    re.compile(r"^\*{0,2}(Subject|件名)\b", re.I),
)
_DATED = re.compile(r"^(On\b|\d{4}[年/-]\s*\d{1,2}[月/-]\s*\d{1,2})")
#: A date with year and time, as mail programs begin the line above a quote.
_STAMPED = re.compile(
    r"^(On\b.*?(\b\d{4}\b|\d{1,2}/\d{1,2}/\d{2}\b)"
    r"|\d{4}[年/-]\s*\d{1,2}[月/-]\s*\d{1,2}).*?\b\d{1,2}:\d{2}"
)
#: How such a line goes on when it is wrapped: with the address or the last words.
_GOES_ON = re.compile(
    r"^(<?[^<>\s]+@[^<>\s]+>|(wrote|のメッセージ|のメール|が書きました)\s*[:：]$)", re.I
)
_WROTE = re.compile(r"(\bwrote|のメッセージ|のメール|が書きました)\s*[:：]?$", re.I)
_ADDRESS = re.compile(r"<[^<>\s]+@[^<>\s]+>")


def _is_quoted(line: str) -> bool:
    return line.lstrip().startswith(">")


def _next_text(lines: list[str], index: int) -> int:
    """The index of the next line that is not blank, or ``len(lines)``."""
    while index < len(lines) and not lines[index].strip():
        index += 1
    return index


def _introduction_end(lines: list[str], start: int, mailbox: str | None) -> int | None:
    """The index after "On ... wrote:" and its kin at ``start``, or None.

    Only the form of a mail program counts: a date with year and time first, a name or address and a colon last, quoted lines below. It
    may be wrapped over three lines, before the address or the last words; any other
    line between can be the writer's own.
    """
    if not _STAMPED.match(lines[start].strip()):
        return None
    joined = ""
    for index in range(start, min(start + 3, len(lines))):
        line = lines[index].strip()
        if not line or _is_quoted(line) or (joined and not _GOES_ON.match(line)):
            return None
        joined = f"{joined} {line}".strip()
        if _is_introduction(joined, mailbox):
            below = _next_text(lines, index + 1)
            quoted = below < len(lines) and _is_quoted(lines[below])
            return index + 1 if quoted else None
        if line.endswith(tuple(".!?。！？")):
            return None
    return None


def _is_introduction(text: str, mailbox: str | None) -> bool:
    """Does ``text`` name a writer and end with a colon ("... wrote:")?"""
    named = _WROTE.search(text) or _ADDRESS.search(text)
    ours = mailbox and mailbox.lower() in text.lower()
    return text.endswith((":", "：")) and bool(named or ours)


def _may_introduce(lines: list[str], start: int, mailbox: str | None) -> bool:
    """May this line, or it and the next two, stand above an old mail without ``>``?

    Good for BORDER only: it needs a date or an address, and may be wrong.
    """
    joined = ""
    for index in range(start, min(start + 3, len(lines))):
        line = lines[index].strip()
        if not line or _is_quoted(line):
            return False
        joined = f"{joined} {line}".strip()
        dated = _DATED.match(joined)
        if _is_introduction(joined, mailbox):
            address = _ADDRESS.search(joined) or not _WROTE.search(joined)
            below = _next_text(lines, index + 1)
            quoted = below < len(lines) and _is_quoted(lines[below])
            return bool((dated or address) and not quoted)
        if not dated:
            return False
    return False


def _kinds(texts: list[str]) -> set[int]:
    """Which of From, date, To and Subject these lines hold."""
    return {n for x in texts for n, kind in enumerate(_KINDS) if kind.match(x)}


def _looks_like_head(lines: list[str], index: int) -> bool:
    """May the header lines of a mail begin here? Good for BORDER only.

    Two kinds before the next blank line. Other lines may stand between them, for a
    long subject is wrapped; they can be the writer's own words too.
    """
    texts = [x.strip() for x in lines[index : index + 10]]
    if not _FIELD.match(texts[0]):
        return False
    return len(_kinds([x for x in takewhile(bool, texts) if _FIELD.match(x)])) >= 2


def _is_header_block(lines: list[str], index: int) -> bool:
    """Do two kinds of header lines stand here with nothing between them?

    What is below may be hidden, so any other line ends the block. Only an indented
    line continues a header line.
    """
    fields: list[str] = []
    for line in lines[index : index + 20]:
        if _is_quoted(line):
            break
        if _FIELD.match(line.strip()):
            fields.append(line.strip())
        elif not (fields and line.strip() and line[0] in " \u3000"):
            break
    return len(_kinds(fields)) >= 2


def _forward_at(lines: list[str], index: int) -> str | None:
    """Does a forwarded mail begin at this line, and how is its text marked?

    "marked": behind ``>``, so what has no ``>`` below it is the writer's. "bare": it
    cannot be told from his words. A line with unusual words needs header lines below.
    """
    line, below = lines[index].strip(), _next_text(lines, index + 1)
    if not (_FORWARD.match(line) or _FORWARD_WORDS.match(line)):
        return None
    if below < len(lines) and _is_quoted(lines[below]):
        return "marked"
    bare = _FORWARD.match(line) or _is_header_block(lines, below)
    return "bare" if bare else None


def _may_be_old(lines: list[str], index: int) -> bool:
    """May an old mail without ``>`` marks begin here (Outlook, a drawn line)?"""
    line = lines[index].strip()
    if any(x.match(line) for x in (_ORIGINAL, _FORWARD, _FORWARD_WORDS)):
        return True
    if _RULE.match(line):
        after = _next_text(lines, index + 1)
        return after < len(lines) and bool(_FIELD.match(lines[after].strip()))
    return _looks_like_head(lines, index)


class _Quote:
    """The quoted lines since the last answer; ``last`` is the one to show."""

    def __init__(self):
        self.last, self.depth, self.goes_on, self.forwarded = "", 0, False, False
        self.count = 0  # all quoted lines so far

    def add(self, line: str) -> None:
        marks = re.match(r"[>\s]*", line).group()
        depth, words = marks.count(">"), line[len(marks) :]
        if not words:
            self.goes_on = False
            return
        self.count += 1
        # format=flowed: a line that ends with a space goes on in the next one.
        joined = self.goes_on and depth == self.depth
        self.last = self.last + words if joined else words
        self.depth, self.goes_on = depth, words.endswith(" ")
        self.forwarded = self.forwarded or bool(
            _FORWARD_WORDS.match(words) or _FORWARD.match(words)
        )

    def shown(self) -> str:
        text = " ".join(self.last.split())
        if len(text) > MAX_QUOTED_CHARS:
            text = text[: MAX_QUOTED_CHARS - 1].rstrip() + "…"
        return "> " + text


def own_lines(
    lines: list[str], mailbox: str | None = None
) -> tuple[list[str], int, int]:
    """(the lines to show, how many quoted lines there are, how many forwarded).

    Each answer stands below the quoted line it answers, the line that introduces a
    quote in ABOVE. Everything else is shown, below BORDER when it may be old.
    """
    kept: list[str] = []
    quote, uncertain = _Quote(), False
    index = 0
    while index < len(lines):
        line = lines[index]
        if _is_quoted(line):
            quote.add(line)
            index += 1
            continue
        quote.goes_on = False
        forward = _forward_at(lines, index)
        if forward == "bare":
            return (
                kept,
                quote.count,
                sum(1 for x in lines[index:] if x.strip()),
            )
        # Its last line may be a password: it is not repeated above his answer.
        quote.forwarded = quote.forwarded or forward == "marked"
        end = _introduction_end(lines, index, mailbox)
        if end is not None:
            while kept and not kept[-1]:
                kept.pop()
            head = " ".join(x.strip() for x in lines[index:end])
            kept.append(ABOVE.format(head))
            index = end
            continue
        border = not uncertain and (
            _may_introduce(lines, index, mailbox) or _may_be_old(lines, index)
        )
        index += 1
        if quote.last and not line.strip():
            continue
        if quote.last:
            while kept and not kept[-1]:
                kept.pop()
            if not quote.forwarded:
                kept.append(quote.shown())
            quote.last = ""
        if border:
            uncertain = True
            kept.append(BORDER)
        poses = _POSES.match(line)  # nobody may fake the border
        kept.append(("(written in the mail) " if poses else "") + line.rstrip())
    return kept, quote.count, 0


# EOF
