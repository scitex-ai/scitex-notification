#!/usr/bin/env python3
"""Hide lines that carry a password. When in doubt a line is hidden.

Found: "Password: x", "パスワード：x", "パスワードは x です", "x is the password",
a label line with the value on a following line, the same in quoted mail
("> ") and in full-width letters. Not found: a password with no such word near
it, or one inside an attachment.
"""

from __future__ import annotations

import re
import unicodedata

HIDDEN = "[password hidden]"
#: Lines after a line with the word in which a lone value is still hidden.
REACH = 3
#: A longer line with the word in it is hidden without a closer look.
MAX_LINE = 5000

_LABEL = (
    r"(?:パ\s*ス\s*ワ\s*[ー\-−‐―]?\s*ド|パ\s*ス\s*コ\s*[ー\-−‐―]?\s*ド|パスフレーズ"
    r"|暗\s*証\s*番\s*号|解凍キー"
    r"|pass[\s_-]*(?:word|code|phrase|key)s?|(?<![a-z])(?:pass|pwd?|pin)(?![a-z]))"
)
_OPEN = r"[「『【\[(<\"'`]{0,4}"
_CLOSE = r"[」』】\])>\"'`]{0,4}"
_VALUE = r"[!-~]{4,64}"
_SAME_LINE = re.compile(
    "|".join(
        (
            rf"{_LABEL}[^:=]{{0,20}}[:=]\s*\S",
            rf"{_LABEL}{_CLOSE}\s*(?:は|が|is|→|->)\s*{_OPEN}{_VALUE}",
            rf"{_LABEL}{_CLOSE}\s*{_OPEN}{_VALUE}{_CLOSE}\s*(?:です|となります)?\s*[。.]?\s*$",
            rf"{_LABEL}.{{0,40}}[「『\"'`]{_VALUE}[」』\"'`]",
            rf"{_VALUE}{_CLOSE}\s*(?:が|is\s+(?:the|your|our)|:).{{0,20}}{_LABEL}",
        )
    ),
    re.I,
)
_WORD = re.compile(_LABEL, re.I)
_LABEL_ENDS = re.compile(rf"{_LABEL}{_CLOSE}\s*(?:は|is)?\s*[:=]?\s*{_CLOSE}\s*$", re.I)
_LONE_VALUE = re.compile(rf"\W*{_VALUE}\W*")
_QUOTE = re.compile(r"^[\s>|]+")


def hide_passwords(text: str) -> str:
    """``text`` with every line that carries a password replaced by ``HIDDEN``."""
    out, next_is_value, reach = [], False, 0
    for line in text.split("\n"):
        plain = _QUOTE.sub("", unicodedata.normalize("NFKC", line)).strip()
        if not plain:
            out.append(line)
            continue
        word = bool(_WORD.search(plain))
        same = word and (len(plain) > MAX_LINE or bool(_SAME_LINE.search(plain)))
        ends = word and not same and bool(_LABEL_ENDS.search(plain))
        short = reach > 0 and len(plain) <= 100
        lone = short and _LONE_VALUE.fullmatch(plain) and "://" not in plain
        out.append(HIDDEN if same or lone or (next_is_value and not ends) else line)
        next_is_value = ends
        reach = REACH if word else max(0, reach - 1)
    return "\n".join(out)


# EOF
