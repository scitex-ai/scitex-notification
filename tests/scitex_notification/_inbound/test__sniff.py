"""Image types come from the bytes."""

from __future__ import annotations

import pytest

from scitex_notification._inbound import heic_to_png, sniff_image


@pytest.mark.parametrize(
    "data, kind",
    [
        (b"\x89PNG\r\n\x1a\n" + b"\x00" * 8, "image/png"),
        (b"\xff\xd8\xff\xe1" + b"\x00" * 8, "image/jpeg"),
        (b"GIF89a" + b"\x00" * 8, "image/gif"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "image/webp"),
        (b"\x00\x00\x00\x18ftypheic\x00\x00", "image/heic"),
        (b"\x00\x00\x00\x18ftypmif1\x00\x00", "image/heif"),
        (b"\x00\x00\x00\x18ftypisom\x00\x00", None),  # MP4 video
        (b"%PDF-1.7", None),
        (b"<svg xmlns=", None),
    ],
)
def test_sniff_image_reads_the_bytes(data, kind):
    # Arrange
    payload = data
    # Act
    found = sniff_image(payload)
    # Assert
    assert found == kind


def test_undecodable_heic_is_not_converted():
    # Arrange
    data = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 16
    # Act
    png = heic_to_png(data)
    # Assert
    assert png is None


# EOF
