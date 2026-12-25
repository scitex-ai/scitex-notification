#!/usr/bin/env python3
"""Bytes of a mail -> text, or None when it is not certain what they say.

A wrong guess would turn the word "password" into signs nobody recognises while
the password next to it stays readable. So UTF-8, ASCII and the Japanese character
sets are read strictly. Western European ones are read when their special letters
stand alone or in pairs, as in real words and not in Japanese under a wrong name.
Everything else is read only when it is plain ASCII.
"""

from __future__ import annotations

import re

_CP932 = {
    "shift_jis", "shift-jis", "sjis", "s-jis", "x-sjis", "ms_kanji", "csshiftjis",
    "windows-31j", "cswindows31j", "cp932", "ms932", "x-ms-cp932", "cp943", "cp943c",
}  # fmt: skip
_JIS = {
    "iso-2022-jp", "csiso2022jp", "iso-2022-jp-ms", "iso-2022-jp-1", "iso-2022-jp-2",
    "iso-2022-jp-3", "iso-2022-jp-ext", "iso-2022-jp-2004", "cp50220", "cp50221",
    "cp50222", "x-windows-iso2022jp",
}  # fmt: skip
_EUC = {"euc-jp", "x-euc-jp", "eucjp", "euc_jp", "eucjp-ms", "eucjp-win", "cp51932"}
_UTF8 = {"", "utf-8", "utf8", "us-ascii", "ascii", "ansi_x3.4-1968"}
_WESTERN = {
    "iso-8859-1", "iso8859-1", "latin1", "latin-1", "iso-8859-15", "iso8859-15",
    "windows-1252", "cp1252",
}  # fmt: skip
#: Bytes a Western text really has in windows-1252; 0x82 and 0x83 begin kana.
_WESTERN_BYTES = re.compile(
    rb"[\x00-\x7f\x80\x84\x85\x8a\x8c\x8e\x91-\x97\x99\x9a\x9c\x9e-\xff]*"
)
_LONG_RUN = re.compile(rb"[\x80-\x9f\xa1-\xff]{3}")
#: Two special signs side by side are letters, quotes or dashes, no kana.
_SIDE_BY_SIDE = re.compile(rb"(?=([\x80-\x9f\xa1-\xff]{2}))")
_PAIR = re.compile(
    rb"[\x84\x85\x8a\x8c\x8e\x91-\x97\x9a\x9c\x9e\x9f\xa1\xab\xbb\xbf\xc0-\xff]{2}"
)
#: Supersets of ASCII: plain ASCII in them is just that.
_ASCII_BASED = re.compile(
    r"iso-8859-\d{1,2}|windows-125\d|gb2312|gbk|gb18030|big5|euc-kr|ks_c_5601-1987|koi8-[ru]"
)
_ESCAPE = re.compile(rb"\x1b(\([BJI]|\$[@B])")
_HALF_WIDTH = re.compile("[\uff61-\uff9f]")


def _strict(data: bytes, *codecs: str) -> str | None:
    for codec in codecs:
        try:
            return data.decode(codec)
        except (UnicodeDecodeError, ValueError):
            continue
    return None


def _western(data: bytes, name: str) -> str | None:
    """UTF-8 under a wrong name, or a text that is Western beyond doubt."""
    text = _strict(data, "utf-8")
    if text is not None:
        return text
    if (
        not _WESTERN_BYTES.fullmatch(data)
        or _LONG_RUN.search(data)
        or not all(_PAIR.fullmatch(m[1]) for m in _SIDE_BY_SIDE.finditer(data))
    ):
        return None
    return _strict(data, "iso-8859-15" if name.endswith("-15") else "cp1252")


def _mostly_utf8(data: bytes) -> str | None:
    """UTF-8 with a few damaged bytes, which stay visible as U+FFFD.

    The filter hides every paragraph with such a sign.
    """
    text = data.decode("utf-8", "replace")
    bad = text.count("\ufffd")
    good = sum(not c.isascii() for c in text) - bad
    return text if bad <= 3 and good >= 10 * bad else None


def _vendor_jis(data: bytes) -> str | None:
    """ISO-2022-JP with the characters Windows adds (circled numbers and so on)."""
    out, mode, start = [], b"(B", 0
    for match in [*_ESCAPE.finditer(data), None]:
        part = data[start : match.start() if match else len(data)]
        if mode in (b"$@", b"$B"):
            text = _double_byte(part)
        elif mode == b"(I":
            text = _strict(bytes(b | 0x80 for b in part), "cp932")
        else:
            text = _strict(part, "ascii")
        if text is None:
            return None
        out.append(text)
        if match:
            mode, start = match[1], match.end()
    return "".join(out)


def _double_byte(part: bytes) -> str | None:
    """Two bytes per character of JIS X 0208, read as Windows does."""
    if len(part) % 2 or any(not 0x21 <= b <= 0x7E for b in part):
        return None
    found = bytearray()
    for row, cell in zip(part[::2], part[1::2]):
        first = (row + 1) // 2 + (0x70 if row <= 0x5E else 0xB0)
        if row % 2:
            second = cell + (0x20 if cell >= 0x60 else 0x1F)
        else:
            second = cell + 0x7E
        found += bytes((first, second))
    return _strict(bytes(found), "cp932")


def decode_strictly(data: bytes, charset: str | None) -> str | None:
    """``data`` as text, or None when the character set is unknown or not kept to."""
    name = (charset or "").strip().strip("\"'").lower()
    if name in _JIS:
        text = _strict(data, "iso2022_jp_ext") or _vendor_jis(data)
    elif name in _CP932:
        text = _strict(data, "cp932")
        if not data.isascii() and text is not None:
            # UTF-8 and EUC-JP often pass as Shift_JIS, as half-width letters.
            euc = _strict(data, "euc_jp") is not None and _HALF_WIDTH.search(text)
            if euc or _strict(data, "utf-8") is not None:
                return None
    elif name in _EUC:
        text = _strict(data, "euc_jp", "euc_jis_2004")
    elif name in _UTF8:
        text = _western(data, name)
        text = _mostly_utf8(data) if text is None else text
    elif name in _WESTERN:
        text = _western(data, name)
    elif _ASCII_BASED.fullmatch(name):
        text = _strict(data, "ascii")
    else:
        text = None
    # ISO-2022-JP under another name leaves its escape sequences behind.
    return None if text is None or re.search(r"\x1b[($]", text) else text


# EOF
