"""FAX number validation: E.164 and Japanese domestic formats."""

import pytest

from scitex_notification._documents import FaxNumberError, parse_fax_number


@pytest.mark.parametrize(
    "text, e164",
    [
        ("03-1234-5678", "+81312345678"),
        ("０３－１２３４－５６７８", "+81312345678"),
        ("(06) 6123 4567", "+81661234567"),
        ("0120-123-456", "+81120123456"),
        ("090-1234-5678", "+819012345678"),
        ("+81 3-1234-5678", "+81312345678"),
        ("+81 03-1234-5678", "+81312345678"),
        ("010-1-212-555-0100", "+12125550100"),
        ("00 44 20 7946 0958", "+442079460958"),
        ("+1 (212) 555-0100", "+12125550100"),
    ],
)
def test_accepted_numbers_normalise_to_e164(text, e164):
    # Arrange
    raw = text
    # Act
    parsed = parse_fax_number(raw)
    # Assert
    assert parsed.e164 == e164


@pytest.mark.parametrize(
    "text",
    ["", "   ", "3-1234-5678", "03-1234-567", "03-1234-567890", "+0312345678",
     "03-1234-ABCD", "+81", "119"],
)  # fmt: skip
def test_rejected_numbers_raise(text):
    # Arrange
    raw = text
    # Act
    ctx = pytest.raises(FaxNumberError)
    # Assert
    with ctx:
        parse_fax_number(raw)


def test_formats_for_a_gateway():
    # Arrange
    number = parse_fax_number("03-1234-5678")
    # Act
    formats = [number.format(s) for s in ("e164", "e164-digits", "national",
                                          "jp-international")]  # fmt: skip
    # Assert
    assert formats == ["+81312345678", "81312345678", "0312345678", "0312345678"]


def test_foreign_number_dialled_from_japan_gets_010():
    # Arrange
    number = parse_fax_number("+1 212 555 0100")
    # Act
    dialled = number.format("jp-international")
    # Assert
    assert dialled == "01012125550100"


def test_foreign_number_has_no_national_form():
    # Arrange
    number = parse_fax_number("+44 20 7946 0958")
    # Act
    ctx = pytest.raises(FaxNumberError)
    # Assert
    with ctx:
        number.national
