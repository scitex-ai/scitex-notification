#!/usr/bin/env python3
"""Header fields of an untrusted message: unfolding, decoding, the one sender."""

from __future__ import annotations

import email
import email.errors
import email.header
import email.policy
import email.utils
import re
import unicodedata

from ._charset import decode_strictly

ADDRESS = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9.-]{1,255}")
#: Characters that show nothing but are not of category C.
_INVISIBLE = re.compile(
    "[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\uffa0"
    "\ufe00-\ufe0f\U000e0100-\U000e01ef]"
)
_HEAD_END = re.compile(rb"\r?\n\r?\n")
_NAME_SPACE = re.compile(rb"(?m)^([!-9;-~]+)[ \t]+:")
_BARE_CR = re.compile(rb"\r(?!\n)")
#: Every sign people type for a hyphen (after NFKC).
_DASH = "[-\u2010-\u2015\u2212\u30fc]"
_LETTER = "[0-9a-z\u00df-\u024f]"
#: What makes another case of a number when it follows: a digit with nothing but a
#: few signs, spaces, "の", "その", "No." or "Nr." before it, whatever the signs are;
#: also a hyphen, and a letter after a dot or line.
_BRANCH = rf"(?:[\W_\u30fc]|の|その|no|nr){{0,8}}\d|{_DASH}|[._]{_LETTER}"
#: Brackets (after NFKC) that close a number: "[R-0001] 12/10".
_BRACKETS = ("[]", "()", "【】", "〔〕")
_FOLD = re.compile(r"\r?\n(?=[ \t])")
_MESSAGE_ID = re.compile(r"<[^<>\s]{1,998}>")
Fields = tuple[tuple[str, str], ...]


def read_fields(raw: bytes, wanted=None) -> Fields:
    """(lower-case name, unfolded value) of every header field, in order.

    ``Name :`` with a space counts as ``Name:``. A header with a CR that ends no
    line can be read in two ways, so its Authentication-Results are left out:
    nothing in such a mail is confirmed.
    """
    end = _HEAD_END.search(raw)
    head = raw[: end.end()] if end else raw
    split_twice = _BARE_CR.search(head) is not None
    head = _NAME_SPACE.sub(rb"\1:", head)
    message = email.message_from_bytes(head, policy=email.policy.compat32)
    found = []
    for name, value in message.raw_items():
        name = name.lower()
        if wanted is not None and name not in wanted:
            continue
        if split_twice and name == "authentication-results":
            continue
        data = str(value).encode("utf-8", "surrogateescape")
        text = _FOLD.sub("", data.decode("utf-8", "replace"))
        found.append((name, re.sub(r"[\r\n]", " ", text).strip()))
    return tuple(found)


def values(fields: Fields, name: str) -> list[str]:
    return [value for key, value in fields if key == name]


def decode_words(text: str) -> str:
    """RFC 2047 encoded words -> text; a broken one never raises.

    A chunk that cannot be decoded for certain starts with U+FFFD, by which
    :func:`._redact.hide_passwords` knows it.
    """
    try:
        chunks = email.header.decode_header(text)
    except (email.errors.HeaderParseError, ValueError):
        return text
    parts = []
    for chunk, charset in chunks:
        if isinstance(chunk, bytes):
            sure = decode_strictly(chunk, charset)
            if sure is None:
                try:
                    sure = "\ufffd" + chunk.decode(charset or "utf-8", "replace")
                except (LookupError, ValueError):
                    sure = "\ufffd" + chunk.decode("utf-8", "replace")
            chunk = sure
        parts.append(chunk)
    return "".join(parts)


def fold_text(text: str) -> str:
    """NFKC without invisible characters; case and spaces stay."""
    text = _INVISIBLE.sub("", unicodedata.normalize("NFKC", _INVISIBLE.sub("", text)))
    if text.isascii() and text.isprintable():
        return text
    return "".join(
        c for c in text if c.isspace() or unicodedata.category(c) not in ("Cc", "Cf")
    )


def squeeze(text: str) -> str:
    """For comparing: as :func:`fold_text`, case folded and without any space."""
    return "".join(unicodedata.normalize("NFKC", fold_text(text).casefold()).split())


normalise_words = squeeze


def names_a_word(subject: str, words) -> bool:
    """One of the (squeezed) ``words`` stands in ``subject``.

    Spaces and case do not count. Where a word begins or ends with a letter or
    a digit, no other may follow there: ``r-0001`` is not in ``R-00012``. Nor may
    a longer number begin or end there: ``R-0001-2``, ``R-0001の2``, ``R-0001(2)``
    and ``AB-R-0001`` are other cases, and so is any number with only signs
    between it and the next digit. A number in brackets of its own with a space
    behind them is finished: ``[R-0001] 12/10``. All kinds of hyphens are the
    same. A Japanese word may stand inside a longer one.
    """
    text = _comparable(subject)
    for word in words:
        start, plain = _pattern(word)
        ends = f"(?!{_LETTER})" if re.match(_LETTER, word[-1]) else ""
        if ends and re.search(r"\d", word):
            ends += f"(?!{_BRANCH})"
            for opened, closed in _BRACKETS:
                own = rf"{re.escape(opened)}\s*{plain}\s*{re.escape(closed)}\s"
                if re.search(own, text):
                    return True
        if re.search(start + plain + ends, text):
            return True
    return False


def names_a_longer_number(subject: str, words) -> bool:
    """A number of the case stands in ``subject`` only as the start of another."""
    if names_a_word(subject, words):
        return False
    text = _comparable(subject)
    numbers = [w for w in words if re.search(r"\d", w) and re.match(_LETTER, w[-1])]
    return any(re.search("".join(_pattern(w)) + r"(?!\d)", text) for w in numbers)


def _comparable(subject: str) -> str:
    text = unicodedata.normalize("NFKC", fold_text(subject).casefold())
    return re.sub(r"\s+", " ", text)


def _pattern(word: str) -> tuple[str, str]:
    """(what may not stand before ``word``, the word with any spaces and dashes)."""
    number = re.search(r"\d", word)
    plain = r"\s*".join(
        _DASH if number and re.match(_DASH, char) else re.escape(char) for char in word
    )
    if not re.match(_LETTER, word[0]):
        return "", plain
    joined = f"(?<!{_LETTER}(?:{_DASH}|[._]))" if number else ""
    return f"(?<!{_LETTER}){joined}", plain


def clean(text: str, single_line: bool = False) -> str:
    """Printable text only: no control, bidi, zero-width or tag characters."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")
    text = _INVISIBLE.sub("", text)
    text = re.sub("[\u2028\u2029\x0b\x0c\x85]", "\n", text)
    text = "".join(c for c in text if c == "\n" or unicodedata.category(c)[0] != "C")
    return " ".join(text.split()) if single_line else text


def single_sender(fields: Fields) -> str | None:
    """The one From address, or None (0 or 2+ fields or addresses, or unclear).

    Two independent parsers must agree, so ``a@client <b@attacker>`` or a
    quoted display name that looks like an address cannot pass for ``a``.
    """
    found = values(fields, "from")
    if len(found) != 1:
        return None
    try:
        pairs = email.utils.getaddresses([found[0]])
        parsed = email.policy.default.header_factory("From", found[0]).addresses
        others = [item.addr_spec for item in parsed]
    except Exception:  # any sender can write here; a parser fault is "no sender"
        return None
    if len(pairs) != 1 or len(others) != 1:
        return None
    address = pairs[0][1].strip().lower()
    if address != others[0].strip().lower() or not ADDRESS.fullmatch(address):
        return None
    return address


def subject_of(fields: Fields) -> str:
    """The decoded subject; empty when there is none or more than one."""
    found = values(fields, "subject")
    return decode_words(found[0]) if len(found) == 1 else ""


def message_id_of(fields: Fields) -> str:
    found = values(fields, "message-id")
    ids = _MESSAGE_ID.findall(found[0]) if len(found) == 1 else []
    return ids[0] if len(ids) == 1 else ""


def answered_ids(fields: Fields) -> set[str]:
    """Message-IDs named by In-Reply-To and References."""
    text = " ".join(values(fields, "in-reply-to") + values(fields, "references"))
    return set(_MESSAGE_ID.findall(text))


# EOF
