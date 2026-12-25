#!/usr/bin/env python3
"""Which tokens of a mail look like a value that opens something.

Dates, times, prices, telephone numbers, measures and known product names do not.
Everything else with digits or special signs does: a hidden order number costs
one question, a shown password cannot be taken back.
"""

from __future__ import annotations

import re

from ._headers import ADDRESS

_CHARS = "[!-~]"
_TOKENS = re.compile(rf"{_CHARS}{{6,}}")
_WRAPPED = re.compile(rf"^([^0-9A-Za-z!-~]*)({_CHARS}{{4,128}})[^0-9A-Za-z!-~]*$")
_AROUND = "<>()[]{}\"'`.,:;"
#: A longer token is no measure or name.
_MAX_NAMED = 80

_THOUSANDS = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?"
_DECIMAL = r"\d{1,4}\.\d{1,3}"
_DATE = (
    r"(?:\d{4}|\d{2})[/.-]\d{1,2}(?:[/.-]\d{1,2})?|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}"
    r"|\d{1,2}/\d{1,2}"
)
_TIME = r"\d{1,2}:\d{2}(?::\d{2})?"
_YEARS = r"(?:19|20)\d\d"
_UNIT = (
    r"(?:[kmgtnpuµμcdh]?(?:hz|pa|bps|b|bit|byte|m|g|s|w|wh|v|a|ah|va|f|h|n|j|l|ω|mol)"
    r"|db[mi]?|k|°?c|rpm|ppm|ppb|px|pt|pcs|dpi|fps|cal|kcal|hours?|days?|min|sec|years?"
    r"|st|nd|rd|th|am|pm|x|d|f|in|ft|%|円|yen|jpy|usd|eur)(?:/[a-z]{1,4}|[²³23])?"
)
_MONEY = rf"(?:us|a|hk|c|nt|s)?[$€£¥](?:{_THOUSANDS}|\d+(?:\.\d+)?)[km]?"
_AMOUNT = rf"(?:{_THOUSANDS}|\d{{1,5}}(?:\.\d{{1,4}})?){_UNIT}"
_ONE = rf"(?:{_MONEY}|{_AMOUNT}|{_THOUSANDS}|{_DATE}|{_TIME}|{_DECIMAL})"
#: One such number or up to four (more could be read in too many ways): "10:00-12:00", "2-4mm", "2026/10~12", "14:00(JST)".
_MEASURE = re.compile(
    rf"@?[+±-]?(?:\d{{1,3}}[-~x*])?{_ONE}(?:[-~x*](?:{_ONE}|\d{{1,3}})){{0,3}}[-~]?"
    rf"(?:\([a-z]{{2,4}}\)?)?|{_YEARS}[-~]{_YEARS}",
    re.I,
)
#: Telephone numbers, house numbers, addresses and versions with dots.
_NUMBERS = re.compile(
    r"\+\d[\d-]{7,16}|0\d{1,4}-\d{1,4}-\d{3,4}|0\d{2,3}-\d{6}|\d{3}-\d{3}-\d{4}"
    r"|\d{1,2}(?:-\d{1,3}){1,3}|\d{1,3}(?:\.\d{1,3}){2,3}"
)
_POSTAL = re.compile(r"\d{3}-\d{4}")
_PRODUCT = (
    r"windows|office|word|excel|powerpoint|outlook|access|teams|iphone|ipad|ipados|ios"
    r"|macos|android|pixel|galaxy|ubuntu|debian|python|java|matlab|chrome|firefox|edge"
    r"|adobe|acrobat|photoshop|illustrator|autocad|solidworks|labview|core|ryzen|xeon"
    r"|usb|hdmi|wi-?fi|bluetooth|ipv|rtx|gtx|iso|jis|iec|ieee|rfc|covid|utf|sha|http"
)
_LABEL = (
    r"no|ver|version|vol|volume|fig|figure|tab|table|sec|section|ch|chapter|eq|rev|page"
    r"|room|item|step|line|phase|level|type|jan|feb|mar|apr|may|june?|july?|aug|sept?|oct"
    r"|nov|dec"
)
#: "Windows11", "GTX1080Ti", "IEEE802.11ax", "No.123", "Dec.10".
_NAMED = re.compile(
    rf"(?:{_PRODUCT})[-.]?\d{{1,5}}(?:\.\d+)*(?:ti|[a-z]{{1,2}})?|(?:{_LABEL})[-.]?\d{{1,4}}(?:\.\d+)*",
    re.I,
)
#: "R-0001", "INV-20261201-01"; after a label only when that speaks of a number.
_CASE_NUMBER = re.compile(r"[A-Z]{1,6}(?:-\d{1,8})+")
_COUNTING_LABEL = re.compile(r"[番件号品]|コード")
_FILE_END = r"\.(?:pdf|docx?|xlsx?|pptx?|csv|txt|zip|jpe?g|png|gif|tiff?|dwg|dxf|html?|xml|json)"
_FILE = re.compile(rf"[^@!#$%^*=?~|\\]+{_FILE_END}", re.I)
#: A value with "@" in a file name is no address.
_ADDRESS = re.compile(rf"(?!.*{_FILE_END}$){ADDRESS.pattern}", re.I)
_LETTERS_INSIDE = re.compile(r"\d[A-Za-z]+\d")
_NAME_BEFORE = re.compile(r"^(?:[A-Za-z./-]{2,12}:|(?:tel|fax)\.)(?=.)", re.I)
#: A company name written into a Japanese one: "株式会社GitHub".
_BRAND = re.compile(r"(?:[A-Z][a-z]{1,9}){2,3}")
_KANJI_END = re.compile(r"[一-鿿ァ-ヶー]$")
#: What makes of a bare number no value: "120000円", "2026年度", "3号館".
_COUNTED = re.compile(
    r"\d\s*[年月日時分秒円万千百億名人個件枚台号階回頁歳本室番丁社式週度割]"
)
_WORD_AND_DIGITS = re.compile(r"[a-z]{5,}\d{2,}")

_USER_IN_LINK = re.compile(r"://[^/\s?#]*@")
_PART = re.compile(r"[/?&=#.]+")
_SLUG = re.compile(r"(?:[a-z]+|\d+)(?:[-_](?:[a-z]+|\d+))*", re.I)


def _is_measure(token: str) -> bool:
    return bool(_MEASURE.fullmatch(token) or _NUMBERS.fullmatch(token))


def _is_ordinary(token: str) -> bool:
    """An address, a link, a file, a measure, a date, a known product or label."""
    if "://" in token or token.startswith("www.") or _ADDRESS.fullmatch(token):
        return True  # of links holds_secret_link() decides
    if len(token) > _MAX_NAMED:
        return False
    if _FILE.fullmatch(token):
        return not _LETTERS_INSIDE.search(token)
    token = _NAME_BEFORE.sub("", token)
    return all(
        _is_measure(part) or _NAMED.fullmatch(part) or re.fullmatch(r"\d{1,3}", part)
        for part in ([token] if _is_measure(token) else token.split("/"))
    )


def is_lone_value(plain: str) -> bool:
    """The line is one token, perhaps with Japanese text around it, and a value."""
    match = _WRAPPED.match(plain)
    if not match or _COUNTED.search(plain):
        return False
    before, token = match[1], match[2].strip(_AROUND)
    if not re.search("[0-9A-Za-z]", token) or _is_ordinary(token):
        return False
    if _COUNTING_LABEL.search(before) and _CASE_NUMBER.fullmatch(token):
        return False
    if re.search("[〒郵]", before) and _POSTAL.fullmatch(token):
        return False
    if _KANJI_END.search(before) and _BRAND.fullmatch(match[2]):
        return False
    return bool(re.search(r"\d|[!#$%&*+=?^~|\\;]|[a-z][A-Z]", token))


def holds_made_up_value(plain: str) -> bool:
    """A token no word, measure or case number looks like."""
    for token in _TOKENS.findall(plain):
        token = token.strip(_AROUND + "/")
        if not re.search("[A-Za-z]", token) or _is_ordinary(token):
            continue
        mixed = all(re.search(kind, token) for kind in ("[a-z]", "[A-Z]", r"\d"))
        if mixed or _WORD_AND_DIGITS.search(token):
            return True
        if re.search(r"[!#$%^*=?~|\\][^!?]", token):
            return True
    return False


def _is_random(part: str) -> bool:
    """A part of a link nobody writes by hand: "Xy7kP2qR9sLmN4", a UUID, a code."""
    if re.fullmatch(r"\d{4,}", part):
        return not re.fullmatch(_YEARS, part)
    if len(part) < 8 or _SLUG.fullmatch(part):
        return len(part) >= 20 and part.isalpha()
    return bool(re.search(r"\d", part) or re.search("[a-z][A-Z]", part))


def holds_secret_link(plain: str, login: bool) -> bool:
    """A link that opens something by itself.

    One with a user name in it always; one with a random part when the mail
    speaks of logging in (``login``).
    """
    for token in _TOKENS.findall(plain):
        if "://" not in token and not token.startswith("www."):
            continue
        if _USER_IN_LINK.search(token):
            return True
        parts = _PART.split(token.partition("://")[2] or token)[1:]
        if login and any(_is_random(part) for part in parts):
            return True
    return False


# EOF
