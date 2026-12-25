#!/usr/bin/env python3
"""Hide what may be a password. What this is not sure of is hidden, not shown.

A paragraph with a word such as "password", "認証コード" or "API key" anywhere in it
is hidden as a whole, and the text after it too: at least three lines, and always
up to the next empty line. So is a paragraph with signs that could not be decoded.
Without any such word a line is hidden when it is one single value-like token or
holds one that looks made up (small and capital letters with digits, or letters
with special signs).

Not found: a password that looks like an ordinary word and stands far from any
word of the list, and one inside an attachment.
"""

from __future__ import annotations

import re

from ._headers import ADDRESS, fold_text, squeeze

HIDDEN = "[password hidden]"
#: So many lines after a line with such a word are hidden, over empty lines too.
REACH = 3

#: Compared without spaces, dashes and long-vowel marks, over line ends too.
_WORDS = re.compile(
    "passwor[dt]|kennwort|motdepasse|contrase|passcode|passphrase|passkey|pincode"
    "|apikey|token|secret(?!ar)|credential"
    "|(?:access|security|auth|authentication|authorization|verification|confirmation"
    "|onetime|login|signin|unlock|activation|private|encryption|decryption|license)"
    "(?:code|key|pass|pin)"
    "|パスワド|パスワト|パスコド|パスフレズ|パスキ|ピンコド|ワンタイム"
    "|パス(?!タ|ポト|テル)|トクン|シクレット|クレデンシャル"
    "|暗証|暗号キ|暗号鍵|秘密鍵|合言葉|合い言葉|解凍キ|解除キ|開封キ|復号キ|復号鍵|共通鍵"
    "|(?:認証|確認|解除|承認|ログイン|セキュリティ|アクセス|api|ライセンス)"
    "(?:コド|キ|番号|鍵|情報)"
    "|(?:コド|キ|鍵)[:=]|文字列"
    "|\ufffd"
    # quoted-printable or HTML codes that were left as they are
    "|(?:=[0-9a-f]{2}){3}|(?:&#x?[0-9a-f]{2,6};){2}"
)
#: Short words, only when they stand alone.
_SHORT = re.compile(
    r"(?<![a-z])(?:pwd?|psw|passwd|pin|otp|p[/.]w|pass(?=\s*(?:[:=|(\[「はがで→-]|$)|\s+(?:is\b|\S*\d))"
    r"|(?:key|code)(?=\s*(?:[:=はが]|is\b)))(?![a-z])"
)
_NOT_COMPARED = re.compile(r"[-_\u2010-\u2015\u2212\u30fc]")
_QUOTE = re.compile(r"^[\s>|]+")
_TOKEN = re.compile(r"[!-~]{6,}")
_WRAPPED = re.compile(r"^[^0-9A-Za-z!-~]*([!-~]{4,128})[^0-9A-Za-z!-~]*$")


def _is_lone_value(plain: str) -> bool:
    """One token with a digit, a special sign or mixed case; a link is none."""
    match = _WRAPPED.match(plain)
    if not match or "://" in plain:
        return False
    token = match[1].strip("<>()[]{}\"'`.,:;")
    if not re.search("[0-9A-Za-z]", token):
        return False
    return bool(re.search(r"\d|[!#$%&*+=?^~|\\;]|[a-z][A-Z]", token))


def _holds_made_up_value(plain: str) -> bool:
    """A token no word or case number looks like; links, addresses, files are fine."""
    for token in _TOKEN.findall(plain):
        token = token.strip("<>()[]{}\"'`.,:;/")
        if "://" in token or token.startswith("www.") or ADDRESS.fullmatch(token):
            continue
        if re.search(r"\.[A-Za-z]{2,4}$", token) or not re.search("[A-Za-z]", token):
            continue
        mixed = all(re.search(kind, token) for kind in ("[a-z]", "[A-Z]", r"\d"))
        if mixed or re.search(r"[!#$%^*=?~|\\][^!?]", token):
            return True
    return False


def _suspicious(lines: list[str]) -> int | None:
    """Index of the last line of the paragraph a word ends in; None without one."""
    last, ends, total, joined = None, [], 0, []
    for number, line in enumerate(lines):
        if _SHORT.search(line.casefold()):
            last = number
        part = _NOT_COMPARED.sub("", squeeze(line))
        joined.append(part)
        total += len(part)
        ends.append(total)
    for match in _WORDS.finditer("".join(joined)):
        found = next(n for n, end in enumerate(ends) if end >= match.end())
        last = max(last or 0, found)
        break
    return last


def hide_passwords(text: str, single_line: bool = False) -> str:
    """``text`` with every doubtful paragraph replaced by ``HIDDEN``.

    ``single_line`` is for a subject or a file name: there a lone token such as
    a case number is no sign of a password.
    """
    lines = text.split("\n")
    plain = [_QUOTE.sub("", fold_text(line)).strip() for line in lines]
    hide, start, reach = [False] * len(lines), 0, 0
    while start < len(lines):
        if not plain[start]:
            start += 1
            continue
        end = start
        while end < len(lines) and plain[end]:
            end += 1
        block = plain[start:end]
        word = _suspicious(block)
        if word is not None or reach > 0:
            hide[start:end] = [True] * (end - start)
        elif not single_line:
            hide[start:end] = [
                _is_lone_value(line) or _holds_made_up_value(line) for line in block
            ]
        reach = max(0, reach - len(block))
        if word is not None:
            reach = max(reach, REACH - (len(block) - 1 - word))
        start = end
    out = []
    for line, hidden in zip(lines, hide):
        if not hidden:
            out.append(line)
        elif not out or out[-1] != HIDDEN:
            out.append(HIDDEN)
    return "\n".join(out)


# EOF
