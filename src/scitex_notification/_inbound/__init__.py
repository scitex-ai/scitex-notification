#!/usr/bin/env python3
"""Received mail: every image a message carries (attachments, inline, cid,
HEIC, remote), identified by content and bounded in size and count."""

from ._images import MAX_IMAGE_BYTES, MAX_IMAGES, MessageImage, extract_message_images
from ._remote import RemoteImageRefused, check_image_url, fetch_remote_image
from ._sniff import IMAGE_TYPES, heic_to_png, sniff_image

__all__ = [
    "IMAGE_TYPES",
    "MAX_IMAGES",
    "MAX_IMAGE_BYTES",
    "MessageImage",
    "RemoteImageRefused",
    "check_image_url",
    "extract_message_images",
    "fetch_remote_image",
    "heic_to_png",
    "sniff_image",
]

# EOF
