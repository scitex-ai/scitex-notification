#!/usr/bin/env python3
"""The part of a mail its writer wrote, and how alike two such parts are.

Quoted mail, signature, greeting and closing are left out, because every
business mail of one sender shares them. Japanese has no spaces between
words, so runs of five characters are compared, not words.
"""

from __future__ import annotations

import html
import re

RUN = 5
# Below this many different runs a text is too short to be judged by its share.
SHORT = 25
# Measured on 189 pairs of really sent mails with a recipient in common
# (28 Dec 2026): one text sent twice 0.98, the most alike other pair 0.63.
ALIKE = 0.7
# No writer adds more than this; the patterns below never see more.
MAX_CHARS = 20_000
_QUOTE_STARTS = re.compile(
    r"^[ \t>＞]*(?:On [^\n]{4,200}(?:\n[^\n]{0,200}){0,2}?wrote:"
    r"|\d{4}[/年.-][^\n]{4,200}(?:のメール|書きました|wrote)[^\n]{0,20}[:：]"
    r"|-{3,} ?(?:Original Message|Forwarded message|元のメッセージ|転送メッセージ)"
    r"|(?:差出人|From|送信者)\s*[:：][^\n]*\n[^\n]*(?:Sent|Date|送信日時|日時|宛先|To)\s*[:：])",
    re.M | re.I,
)
_SIGNATURE = re.compile(r"^(?:-- ?|[-_=*＊─━―－]{5,})\s*$", re.M)
_PHONE = re.compile(r"^ ?(?:iPhoneから送信|Sent from my \w+) ?$", re.M)
_POLITE = re.compile(
    r"(?:いつも|平素より|大変)*お世話になって(?:おり|い)ます|(?:株式会社)?\s*SciTeX\s*の[^\s、。]{1,6}(?:です|でございます)"
    r"|(?:何卒|どうぞ|引き続き|今後とも)*、?(?:よろしく|宜しく)お願い(?:いたし|致し|申し上げ|し)ます"
    r"|お忙しいところ(?:恐れ入りますが|恐縮ですが)?|お手数をおかけ(?:いたし|し)ますが"
    r"|ご連絡(?:いただき|を?頂き)?、?ありがとうございま(?:す|した)|ご確認(?:のほど|いただけますと幸いです)?"
    r"|(?:best|kind) regards|^dear [^\n]{1,60}$|^[^\n]{1,40}(?:様|御中|各位)\s*$",
    re.I | re.M,
)


def plain_text(message) -> str:
    """The text body of a parsed mail; an HTML body without its tags."""
    part = message.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    text = str(part.get_content()).replace("\r\n", "\n")
    if part.get_content_subtype() == "html":
        text = re.sub(r"(?is)<(style|script)\b.*?</\1>", "", text)
        text = re.sub(r"(?i)<(?:br|/p|/div|/tr|/li)\b[^>]*>", "\n", text)
        text = html.unescape(re.sub(r"<[^>]+>", "", text))
    return text


def new_text(text: str) -> str:
    """What the writer added: no quoted mail, no signature.

    When nothing stands above the quoted mail the answers are below or
    between it, so then every line without a quote mark is taken.
    """
    # Long runs of empty lines would make the patterns below very slow.
    text = re.sub(r"[ \t\r\f\v\u3000]+", " ", text[: 4 * MAX_CHARS])
    text = re.sub(r"\n[ \n]*\n", "\n\n", text)[:MAX_CHARS]
    text = _PHONE.sub("", text)
    quote = _QUOTE_STARTS.search(text)
    above = text[: quote.start()] if quote else text
    lines = [li for li in above.splitlines() if not re.match(r"\s*[>＞]", li)]
    if quote and not "".join(lines).strip():
        rest = text[quote.end() :]
        return "\n".join(
            li for li in rest.splitlines() if not re.match(r"\s*[>＞]", li)
        ).strip()
    above = "\n".join(lines)
    end = next(
        (m for m in _SIGNATURE.finditer(above) if above[: m.start()].strip()), None
    )
    return (above[: end.start()] if end else above).strip()


def _runs(text: str) -> set[str]:
    text = re.sub(r"[\W_]+", "", _POLITE.sub("", text)).casefold()
    return {text[i : i + RUN] for i in range(max(1, len(text) - RUN + 1))} - {""}


def likeness(one: str, other: str) -> float:
    """0 to 1: the share of the shorter new part that is in the other one.

    A part too short to be judged counts only when both are the same.
    """
    a, b = _runs(new_text(one)), _runs(new_text(other))
    if not a or not b:
        return 0.0
    if min(len(a), len(b)) < SHORT:
        return 1.0 if a == b else 0.0
    return len(a & b) / min(len(a), len(b))


def case_marks(text: str) -> set[str]:
    """What names a case in a text: names in 「」 and numbers of five or more."""
    names = {re.sub(r"\s+", "", n) for n in re.findall(r"「([^「」]{6,200})」", text)}
    numbers = re.findall(r"(?<![0-9A-Za-z])[0-9A-Za-z][0-9A-Za-z-]{4,}", text)
    return names | {n for n in numbers if sum(c.isdigit() for c in n) >= 4}


# EOF
