#!/usr/bin/env python3
"""Identify image bytes by content (never by the declared type or name)."""

from __future__ import annotations

from typing import Optional

# Allowed image types and the extension a saved file gets.
IMAGE_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/heic": ".heic",
    "image/heif": ".heif",
}
_HEIC_BRANDS = {b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx"}
_HEIF_BRANDS = {b"mif1", b"msf1", b"heif"}


def sniff_image(data: bytes) -> Optional[str]:
    """The allowed image type the bytes really are, or None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in _HEIC_BRANDS:
            return "image/heic"
        if brand in _HEIF_BRANDS:
            return "image/heif"
    return None


def describe_content(data: bytes) -> str:
    """Short name of what non-image bytes look like, for a skipped line."""
    if data[4:8] == b"ftyp":
        return "ftyp/" + data[8:12].decode("ascii", "replace").strip()
    return "unrecognised data"


def heic_to_png(data: bytes) -> Optional[bytes]:
    """PNG bytes of a HEIC/HEIF image when pillow-heif is installed, else None.

    Install the ``heic`` extra (``scitex-notification[heic]``) to convert
    iPhone photos; without it they are kept as HEIC.
    """
    try:
        import io

        import pillow_heif
        from PIL import Image
    except ImportError:
        return None
    try:
        pillow_heif.register_heif_opener()
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            out = io.BytesIO()
            image.save(out, format="PNG")
            return out.getvalue()
    except Exception:  # noqa: BLE001 - an undecodable image is kept as-is
        return None


# EOF
