"""Images in received mail, from raw RFC 5322 messages shaped like real mail apps."""

from __future__ import annotations

import base64
import email
import email.policy
import importlib.util

import pytest

from scitex_notification import RemoteImageRefused, extract_message_images

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x01" * 64
HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x02" * 64
HAS_PILLOW_HEIF = importlib.util.find_spec("pillow_heif") is not None


def b64(data: bytes) -> str:
    return base64.encodebytes(data).decode()


def parse(raw: str):
    return email.message_from_bytes(raw.encode(), policy=email.policy.default)


# iPhone Mail reply with a photo placed in the text: multipart/alternative whose
# HTML alternative is multipart/related holding the JPEG inline by Content-ID.
IPHONE = f"""\
From: Yusuke Watanabe <ywatanabe@scitex.ai>
To: agent@scitex.ai
Subject: Re: [SciTeX][w] DONE: x
Message-Id: <A1B2C3D4-0000-4000-8000-000000000001@scitex.ai>
Mime-Version: 1.0 (1.0)
X-Mailer: iPhone Mail (22B83)
Content-Type: multipart/alternative; boundary=Apple-Mail-ALT

--Apple-Mail-ALT
Content-Type: text/plain; charset=utf-8
Content-Transfer-Encoding: quoted-printable

Here it is

--Apple-Mail-ALT
Content-Type: multipart/related; type="text/html"; boundary=Apple-Mail-REL

--Apple-Mail-REL
Content-Type: text/html; charset=utf-8
Content-Transfer-Encoding: 7bit

<html><body><div>Here it is</div><img src="cid:2F8A1C6E-77AA-4B7B-9E00-1D2C3B4A5F60" alt="IMG_0412.jpeg"></body></html>
--Apple-Mail-REL
Content-Type: image/jpeg; name=IMG_0412.jpeg; x-apple-part-url=2F8A1C6E-77AA-4B7B-9E00-1D2C3B4A5F60
Content-Disposition: inline; filename=IMG_0412.jpeg
Content-Id: <2F8A1C6E-77AA-4B7B-9E00-1D2C3B4A5F60>
Content-Transfer-Encoding: base64

{b64(JPEG)}
--Apple-Mail-REL--

--Apple-Mail-ALT--
"""

# Thunderbird/Gmail style: no Content-Disposition at all on the inline PNG.
NO_DISPOSITION = f"""\
From: a@example.org
To: agent@example.org
Subject: x
Content-Type: multipart/related; boundary=R

--R
Content-Type: text/html; charset=utf-8

<p><img src="cid:part1.abc@example.org"></p>
--R
Content-Type: image/png
Content-ID: <part1.abc@example.org>
Content-Transfer-Encoding: base64

{b64(PNG)}
--R--
"""

# Mislabelled attachment and an iPhone HEIC photo.
MIXED = f"""\
From: a@example.org
To: agent@example.org
Subject: x
Content-Type: multipart/mixed; boundary=M

--M
Content-Type: text/plain

see attached
--M
Content-Type: application/octet-stream; name=chart.png
Content-Disposition: attachment; filename=chart.png
Content-Transfer-Encoding: base64

{b64(PNG)}
--M
Content-Type: image/heic; name=IMG_0001.HEIC
Content-Disposition: attachment; filename=IMG_0001.HEIC
Content-Transfer-Encoding: base64

{b64(HEIC)}
--M
Content-Type: application/pdf; name=paper.pdf
Content-Disposition: attachment; filename=paper.pdf
Content-Transfer-Encoding: base64

{b64(b"%PDF-1.7 not an image")}
--M--
"""

# A picture pasted from a web page: only a remote <img>, "View image" in text.
REMOTE = """\
From: a@example.org
To: agent@example.org
Subject: x
Content-Type: multipart/alternative; boundary=A

--A
Content-Type: text/plain; charset=utf-8

look at this
View image
--A
Content-Type: text/html; charset=utf-8

<p>look at this</p><img src="https://media.example.com/img/abc.png?x=1" alt="View image">
--A--
"""


def test_iphone_inline_photo_is_found_by_content_id():
    # Arrange
    message = parse(IPHONE)
    # Act
    images, _ = extract_message_images(message)
    # Assert
    assert [(i.content_type, i.filename, i.origin) for i in images] == [
        ("image/jpeg", "IMG_0412.jpeg", "cid")
    ]


def test_inline_part_without_disposition_is_found():
    # Arrange
    message = parse(NO_DISPOSITION)
    # Act
    images, _ = extract_message_images(message)
    # Assert
    assert [(i.content_type, i.origin, i.data) for i in images] == [
        ("image/png", "cid", PNG)
    ]


def test_mislabelled_attachment_is_typed_by_its_bytes():
    # Arrange
    message = parse(MIXED)
    # Act
    images, _ = extract_message_images(message)
    # Assert
    assert (images[0].content_type, images[0].origin) == ("image/png", "attachment")


@pytest.mark.skipif(
    HAS_PILLOW_HEIF, reason="converter installed; covered by conversion"
)
def test_heic_is_kept_when_no_converter_is_installed():
    # Arrange
    message = parse(MIXED)
    # Act
    images, _ = extract_message_images(message)
    # Assert
    assert (images[1].content_type, images[1].converted_from) == ("image/heic", None)


def test_non_image_attachment_is_skipped_with_a_reason():
    # Arrange
    message = parse(MIXED)
    # Act
    _, skipped = extract_message_images(message)
    # Assert
    assert any(
        "paper.pdf" in line and "not an allowed image" in line for line in skipped
    )


def test_remote_image_is_listed_but_not_fetched_by_default():
    # Arrange
    message = parse(REMOTE)
    # Act
    images, skipped = extract_message_images(message)
    # Assert
    assert (images, skipped) == (
        [],
        ["remote image from media.example.com: not fetched"],
    )


def test_remote_image_is_fetched_through_the_given_fetcher():
    # Arrange: a fetcher returning real PNG bytes (the network one is tested apart)
    seen = []

    def fetcher(url, max_bytes):
        seen.append(url)
        return PNG

    message = parse(REMOTE)
    # Act
    images, _ = extract_message_images(message, fetch_remote=fetcher)
    # Assert
    assert (seen, [(i.origin, i.source, i.filename) for i in images]) == (
        ["https://media.example.com/img/abc.png?x=1"],
        [("remote", "media.example.com", "abc.png")],
    )


def test_refused_remote_image_is_reported():
    # Arrange
    def fetcher(url, max_bytes):
        raise RemoteImageRefused("media.example.com: resolves to a non-public address")

    message = parse(REMOTE)
    # Act
    _, skipped = extract_message_images(message, fetch_remote=fetcher)
    # Assert
    assert skipped == [
        "remote image from media.example.com: media.example.com: resolves to a "
        "non-public address"
    ]


def test_size_limit_applies_to_inline_images():
    # Arrange
    message = parse(NO_DISPOSITION)
    # Act
    images, skipped = extract_message_images(message, max_bytes=10)
    # Assert
    assert (images, "over 10" in skipped[0]) == ([], True)


def test_count_limit_applies_across_kinds():
    # Arrange
    message = parse(MIXED)
    # Act
    images, skipped = extract_message_images(message, max_count=1)
    # Assert
    assert (len(images), any("over 1 images" in line for line in skipped)) == (1, True)


def test_same_picture_referenced_twice_is_returned_once():
    # Arrange: the remote URL serves the same bytes as the inline part
    raw = NO_DISPOSITION.replace(
        '<p><img src="cid:part1.abc@example.org"></p>',
        '<p><img src="cid:part1.abc@example.org"><img src="https://x.example.com/a.png"></p>',
    )
    # Act
    images, _ = extract_message_images(parse(raw), fetch_remote=lambda u, m: PNG)
    # Assert
    assert len(images) == 1


# EOF


def _real_heic() -> bytes:
    pillow_heif = pytest.importorskip("pillow_heif")
    from io import BytesIO

    from PIL import Image

    pillow_heif.register_heif_opener()
    out = BytesIO()
    Image.new("RGB", (16, 16), (200, 30, 30)).save(out, format="HEIF")
    return out.getvalue()


def test_iphone_heic_photo_is_converted_to_png_when_possible():
    # Arrange: a real HEIC encoded by pillow-heif, sent the way iPhone Mail does
    heic = _real_heic()
    raw = MIXED.replace(b64(HEIC), b64(heic))
    # Act
    images, _ = extract_message_images(parse(raw))
    # Assert
    assert (images[1].content_type, images[1].converted_from, images[1].data[:4]) == (
        "image/png",
        "image/heic",
        b"\x89PNG",
    )
