#!/usr/bin/env python3
"""FAX numbers: E.164 and Japanese domestic formats, checked before any send.

Accepted input (spaces, hyphens, dots and parentheses are ignored):

* E.164: ``+`` and 8-15 digits, first digit 1-9 (``+81 3-1234-5678``);
* ``00`` / ``010`` international prefix (ITU / Japan) followed by the
  country code (``010-1-212-555-0100``);
* Japanese domestic: a trunk ``0`` and 10 or 11 digits in total
  (``03-1234-5678``, ``0120-123-456``, ``090-1234-5678``), read as ``+81``.

A number without ``+``, without an international prefix and without a
leading trunk ``0`` is ambiguous and refused, never guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = ["FaxNumber", "FaxNumberError", "NUMBER_FORMATS", "parse_fax_number"]

_SEPARATORS = re.compile(r"[\s\-.()‐-―ー－]")
_FULLWIDTH = str.maketrans("０１２３４５６７８９＋", "0123456789+")
_JP_CC = "81"

#: Formats a gateway may want the number in (``format_number``).
NUMBER_FORMATS = ("e164", "e164-digits", "national", "jp-international")


class FaxNumberError(ValueError):
    """The text is not a dialable FAX number."""


@dataclass(frozen=True)
class FaxNumber:
    """A validated number. ``e164`` is canonical (``+81312345678``)."""

    e164: str
    country_code: str
    raw: str

    @property
    def digits(self) -> str:
        """E.164 without the ``+``."""
        return self.e164[1:]

    @property
    def national(self) -> str:
        """Japanese domestic form (``0312345678``); only for ``+81`` numbers."""
        if self.country_code != _JP_CC:
            raise FaxNumberError(
                f"{self.e164} is not a Japanese number; no domestic form"
            )
        return "0" + self.digits[len(_JP_CC) :]

    def format(self, style: str) -> str:
        """The number in one of :data:`NUMBER_FORMATS`."""
        if style == "e164":
            return self.e164
        if style == "e164-digits":
            return self.digits
        if style == "national":
            return self.national
        if style == "jp-international":
            # Dialled from Japan: domestic numbers keep the trunk 0, others
            # get the 010 international prefix.
            return self.national if self.country_code == _JP_CC else "010" + self.digits
        raise FaxNumberError(
            f"unknown number format {style!r}; use one of {', '.join(NUMBER_FORMATS)}"
        )


# Country codes are 1-3 digits; the one-digit and two-digit ones that exist.
_CC1 = {"1", "7"}
_CC2 = {
    "20", "27", "30", "31", "32", "33", "34", "36", "39", "40", "41", "43",
    "44", "45", "46", "47", "48", "49", "51", "52", "53", "54", "55", "56",
    "57", "58", "60", "61", "62", "63", "64", "65", "66", "81", "82", "84",
    "86", "90", "91", "92", "93", "94", "95", "98",
}  # fmt: skip


def _country_code(digits: str) -> str:
    if digits[:1] in _CC1:
        return digits[:1]
    if digits[:2] in _CC2:
        return digits[:2]
    return digits[:3]


def _from_international(digits: str, raw: str) -> FaxNumber:
    if not re.fullmatch(r"[1-9]\d{7,14}", digits):
        raise FaxNumberError(
            f"{raw!r}: an international number is 8-15 digits after the prefix "
            "and does not start with 0"
        )
    cc = _country_code(digits)
    if cc == _JP_CC and digits[2:3] == "0":
        # "+81 03-..." keeps the domestic trunk 0 by mistake: drop it.
        digits = cc + digits[3:]
        if not re.fullmatch(r"\d{11,12}", digits):
            raise FaxNumberError(f"{raw!r}: not a valid Japanese number")
    return FaxNumber(e164="+" + digits, country_code=cc, raw=raw)


def parse_fax_number(text: str) -> FaxNumber:
    """Validate ``text`` and return its canonical :class:`FaxNumber`.

    Raises :class:`FaxNumberError` with the reason for anything else.
    """
    if not isinstance(text, str) or not text.strip():
        raise FaxNumberError("FAX number is empty")
    raw = text.strip()
    compact = _SEPARATORS.sub("", raw.translate(_FULLWIDTH))
    if compact.startswith("+"):
        body = compact[1:]
        if not body.isdigit():
            raise FaxNumberError(f"{raw!r}: only digits may follow '+'")
        return _from_international(body, raw)
    if not compact.isdigit():
        raise FaxNumberError(f"{raw!r}: a FAX number has digits only")
    if compact.startswith("010"):
        return _from_international(compact[3:], raw)
    if compact.startswith("00"):
        return _from_international(compact[2:], raw)
    if compact.startswith("0"):
        if len(compact) not in (10, 11):
            raise FaxNumberError(
                f"{raw!r}: a Japanese domestic number has 10 or 11 digits "
                f"including the leading 0 (got {len(compact)})"
            )
        return FaxNumber(e164="+" + _JP_CC + compact[1:], country_code=_JP_CC, raw=raw)
    raise FaxNumberError(
        f"{raw!r} is ambiguous: write it as +<country code><number> (E.164) "
        "or as a Japanese domestic number starting with 0"
    )


# EOF
