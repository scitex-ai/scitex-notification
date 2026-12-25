#!/usr/bin/env python3
"""Hide what may be a password. What this is not sure of is hidden, not shown.

A paragraph with a word such as "password", "認証コード" or "API key" anywhere in it
is hidden as a whole, and the text after it too: at least three lines, and always
up to the next empty line. So is a paragraph with signs that could not be decoded.
Without any such word a line is hidden when it holds one single value-like token
or one that looks made up (small and capital letters with digits, or letters with
special signs). Dates, times, prices, telephone numbers, measures and product
names are neither: a filter that hides ordinary mails is of no use.

Not found: a password that looks like an ordinary word and stands far from any
word of the list, and one inside an attachment.
"""

from __future__ import annotations

import re

from ._headers import ADDRESS, fold_text, squeeze

HIDDEN = "[password hidden]"
#: So many lines after a line with such a word are hidden, over empty lines too.
REACH = 3

_KANA = "ァ-ヶー"
#: Compared without spaces, dashes and long-vowel marks, over line ends too. Only
#: words so long or so rare that no other words run together into them.
_WORDS = re.compile(
    "passwor[dt]|kennwort|motdepasse|contrase[nñ]a|passcode|passphrase|passkey"
    "|apikey|credential"
    "|パスワド|パスワト|パスコド|パスフレズ|パスキ(?![ァ-ヶ])|ピンコド|ワンタイム"
    "|トクン|シクレット|クレデンシャル"
    "|暗証|暗号キ(?![ァ-ヶ])|暗号鍵|秘密鍵|合言葉|合い言葉|復号鍵|共通鍵"
    "|(?:解凍|解除|開封|復号|認証|ログイン)(?:用|キ(?![ァ-ヶ])|キワド|パス)"
    "|(?:認証|確認|解除|承認|ログイン|セキュリティ|アクセス|api|ライセンス)"
    "(?:コド|キ(?![ァ-ヶ])|番号|鍵)|(?:認証|ログイン)情報"
    "|\ufffd"
    # quoted-printable or HTML codes that were left as they are
    "|(?:=[0-9a-f]{2}){3}|(?:&#x?[0-9a-f]{2,6};){2}"
)
#: Short Japanese words, compared without spaces: not as a part of キャンパス or
#: パースペクティブ, スキー or バーコード.
_SHORT_KANA = re.compile(
    rf"(?<![{_KANA}])パス(?![{_KANA}]|し|す)"
    r"|(?<!キャン)(?<!コン)(?<!バイ)(?<!オリン)パス[:=]"
    rf"|(?<![{_KANA}一-鿿])(?:コード|キー|鍵|カギ)[:=はが]"
    r"|暗号化.{0,6}[:=]"
)
#: Short words, compared with their spaces, only when they stand alone.
_SHORT = re.compile(
    r"tokens?(?![a-z])|secrets?(?![a-z])|t o k e n|s e c r e t|passw[a-z]{1,4}(?![a-z])"
    r"|(?:access|security|auth|authentication|authorization|verification|confirmation"
    r"|one[\s-]?time|log-?in|sign-?in|unlock|activation|private|encryption|decryption"
    r"|license|pin)[\s_-]*(?:code|key|pass|pin)s?(?![a-z])"
    r"|(?<![a-z0-9])(?:"
    r"(?:pwd?|psw|passwd|otp|p[/.]w)(?![a-z])"
    r"|pin(?![a-z])(?=\s*(?:[:=はが番]|no\b|is\b|\d{4}))"
    r"|(?<!low[ -])(?<!high[ -])(?<!band[ -])pass(?![a-z])"
    r"(?=\s*(?:[:=|(\[「はがで→]|$)|\s+(?:is\b|\S*\d))"
    r"|(?<!zip )(?<!postal )(?<!country )(?<!source )(?<!area )(?<!product )"
    r"code(?=\s*(?:[:=はが]|is\b))"
    r"|key(?=\s*(?:[:=はが]|is\s+(?!to\b|that\b|the\b|not\b|a\b)))"
    r")"
    r"|(?:^|[^a-z\s-])[ ]*pass[ ]+\S+[ ]*$",
    re.M,
)
_NUMBER = r"\d[\d,.:/]*"
_UNIT = (
    r"(?:[kmgtnpuµμcdh]?(?:hz|pa|bps|b|bit|byte|m|g|s|w|wh|v|a|ah|va|f|h|n|j|l|ω|mol)"
    r"|db[mi]?|k|°?c|rpm|ppm|ppb|px|pt|pcs|dpi|fps|cal|kcal|hours?|days?|min|sec|years?"
    r"|st|nd|rd|th|am|pm|x|d|f|in|ft|%|円|yen|jpy|usd|eur)(?:/[a-z]{1,4}|[²³23])?"
)
_MONEY = r"(?:us|a|hk|c|nt|s)?[$€£¥]"
#: A number that says what it is by its signs, currency or unit; also from-to.
_MEASURE = re.compile(
    rf"@?[+±-]?(?:{_MONEY})?{_NUMBER}(?:{_UNIT})?"
    rf"(?:[-~x*()](?:(?:{_MONEY})?{_NUMBER}(?:{_UNIT})?)?)*(?:\([a-z]{{2,4}}\)?)?",
    re.I,
)
#: "Windows11", "iPhone15", "No.123", "Ver.3.2", "R-0001", "AB-12-3".
_NAMED = re.compile(
    r"i?[A-Z][a-z]{2,}[-.]?\d{1,4}(?:\.\d+)*|[Nn]o\.?\d+|[Vv]er\.?\d+(?:\.\d+)*"
    r"|[A-Z]{1,6}(?:-\d{1,8})+|[A-Z]{2,6}\d{1,4}|[A-Z]{3,6}\d{1,4}[A-Za-z]{1,2}|IPv[46]|IEEE802\.\d+[a-z]{0,2}"
)
#: "GitHub", "LinkedIn": two or three capitalised words in one.
_BRAND = re.compile(r"(?:[A-Z][a-z]{1,9}){2,3}")
_FILE = re.compile(
    r".+\.(?:pdf|docx?|xlsx?|pptx?|csv|txt|zip|jpe?g|png|gif|tiff?|dwg|dxf|html?|xml|json)",
    re.I,
)
_NAME_BEFORE = re.compile(r"^[A-Za-z./-]{2,12}:(?=.)")
#: What makes of a bare number no value: "120000円", "2026年度", "3号館".
_COUNTED = re.compile(
    r"\d\s*[年月日時分秒円万千百億名人個件枚台号階回頁歳本室番丁社式週度割]"
)
#: A longer token is no measure or name.
_MAX_NAMED = 80
_NOT_COMPARED = re.compile(r"[-_\u2010-\u2015\u2212\u30fc]")
_QUOTE = re.compile(r"^[\s>|]+")
_TOKEN = re.compile(r"[!-~]{6,}")
_WRAPPED = re.compile(r"^[^0-9A-Za-z!-~]*([!-~]{4,128})[^0-9A-Za-z!-~]*$")


def _is_ordinary(token: str, alone: bool = False) -> bool:
    """An address, a link, a file, a measure, a date, a product or case number.

    ``alone`` is for a token with nothing around it: there only what cannot well
    be a value counts, so "Sunflower26" on a line of its own stays hidden.
    """
    if "://" in token or token.startswith("www.") or ADDRESS.fullmatch(token):
        return True
    if len(token) > _MAX_NAMED:
        return False
    if _FILE.fullmatch(token):
        return True
    token = _NAME_BEFORE.sub("", token)
    if _MEASURE.fullmatch(token) and not token.isdigit():
        return True
    if _BRAND.fullmatch(token):
        return True
    parts = token.split("/")
    return not alone and all(
        _NAMED.fullmatch(part) or (_MEASURE.fullmatch(part) and not part.isdigit())
        for part in parts
    )


def _is_lone_value(plain: str) -> bool:
    """One token with a digit, a special sign or mixed case, and it is not ordinary."""
    match = _WRAPPED.match(plain)
    if not match or _COUNTED.search(plain):
        return False
    token = match[1].strip("<>()[]{}\"'`.,:;")
    if not re.search("[0-9A-Za-z]", token):
        return False
    if _is_ordinary(token, alone=match[1] == plain):
        return False
    return bool(re.search(r"\d|[!#$%&*+=?^~|\\;]|[a-z][A-Z]", token))


def _holds_made_up_value(plain: str) -> bool:
    """A token no word, measure or case number looks like."""
    for token in _TOKEN.findall(plain):
        token = token.strip("<>()[]{}\"'`.,:;/")
        if not re.search("[A-Za-z]", token) or _is_ordinary(token):
            continue
        mixed = all(re.search(kind, token) for kind in ("[a-z]", "[A-Z]", r"\d"))
        if mixed or re.search(r"[!#$%^*=?~|\\][^!?]", token):
            return True
    return False


def _last_line(pattern: re.Pattern, parts: list[str], between: str = "") -> int | None:
    """Index of the part the last match in the joined ``parts`` ends in."""
    end = max((m.end() for m in pattern.finditer(between.join(parts))), default=None)
    if end is None:
        return None
    total = 0
    for number, part in enumerate(parts):
        total += len(part)
        if total >= end:
            return number
        total += len(between)
    return len(parts) - 1


def _suspicious(lines: list[str]) -> int | None:
    """Index of the last line of the paragraph a word ends in; None without one."""
    close = [squeeze(line) for line in lines]
    found = (
        _last_line(_WORDS, [_NOT_COMPARED.sub("", line) for line in close]),
        _last_line(_SHORT_KANA, close),
        _last_line(_SHORT, [line.casefold() for line in lines], "\n"),
    )
    return max((number for number in found if number is not None), default=None)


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
