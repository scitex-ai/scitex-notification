#!/usr/bin/env python3
"""Hide what may be a password. What this is not sure of is hidden, not shown.

A paragraph with a word such as "password", "認証コード" or "API key" anywhere in it
is hidden as a whole, and the text after it too: at least three lines, and always
up to the next empty line. So is a paragraph with signs that could not be decoded.
Without any such word a line is hidden when it holds one single value-like token
or one that looks made up (small and capital letters with digits, or letters with
special signs). Dates, times, prices, telephone numbers, measures and known
product names are neither (:mod:`._values`). So is a link with a user name in it,
and one with a random path in a mail that speaks of logging in.

Not found: a password that looks like an ordinary word and stands far from any
word of the list, and one inside an attachment.
"""

from __future__ import annotations

import re

from ._headers import fold_text, squeeze
from ._values import holds_made_up_value, holds_secret_link, is_lone_value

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
_NOT_COMPARED = re.compile(r"[-_\u2010-\u2015\u2212\u30fc]")
#: A mail with such a word may bring a link that logs its reader in.
_LOGIN = re.compile(
    r"log[ -]?(?:in|on)\b|sign[ -]?in\b|\breset|\bverif|\bactivat|\bconfirm your|\binvit"
    r"|magic link|ログイン|サインイン|再設定|リセット|本人確認|有効化|アクティベ|認証|招待"
    r"|\bvalid for\b|有効期限|[1一]回限り|入室|マイページ"
)
_CODE = (
    r"(?:(?<!zip )(?<!postal )(?<!country )(?<!source )(?<!area )\bcodes?\b"
    r"|\blog[ -]?(?:in|on)\b|\bsign[ -]?in\b|\bverif[a-z]*|\benter\b|ログイン|サインイン|入力"
    r"|(?<![ァ-ヶー一-鿿])コード|認証)"
)
#: Four to eight digits that are no date, amount or measure; also "G-482913".
_DIGITS = (
    r"(?:(?<![\d/.,:$€£¥-])|(?<=(?<![a-z\d])[a-z]-)(?=\d{6}(?!\d)))"
    r"(?!(?:19|20)\d\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])(?!\d))"
    r"(?:\d{4,8}|\d{3}[ -]\d{3})"
    r"(?![\d/,:-]|\.\d|\s*[円年月日時分名人個件枚台本点%]"
    r"|\s*(?:[kmg]?(?:hz|w|v|a|m|g|b|pa)|mm|cm|yen|jpy|usd|eur)\b)"
)
#: "482913 is your code", "Use 482913 to sign in", "Enter 482913".
_CODE_NEAR = re.compile(rf"{_CODE}.{{0,60}}?{_DIGITS}|{_DIGITS}.{{0,60}}?{_CODE}", re.S)
_QUOTE = re.compile(r"^[\s>|]+")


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
        _last_line(_CODE_NEAR, [line.casefold() for line in lines], "\n"),
    )
    return max((number for number in found if number is not None), default=None)


def hide_passwords(text: str, single_line: bool = False) -> str:
    """``text`` with every doubtful paragraph replaced by ``HIDDEN``.

    ``single_line`` is for a subject or a file name: there a lone token such as
    a case number is no sign of a password.
    """
    lines = text.split("\n")
    plain = [_QUOTE.sub("", fold_text(line)).strip() for line in lines]
    login = bool(_LOGIN.search("\n".join(plain).casefold()))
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
                is_lone_value(line)
                or holds_made_up_value(line)
                or holds_secret_link(line, login)
                for line in block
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
