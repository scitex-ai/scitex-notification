#!/usr/bin/env python3
"""Received mail: every image a message carries (attachments, inline, cid,
HEIC, remote), identified by content and bounded in size and count; and the
new text of a reply, quotes cut, never shortened unless config says so."""

from ._images import MAX_IMAGE_BYTES, MAX_IMAGES, MessageImage, extract_message_images
from ._remote import RemoteImageRefused, check_image_url, fetch_remote_image
from ._reply_body import (
    InboxConfig,
    clean_text,
    extract_reply_body,
    limit_body,
    load_inbox_config,
    plain_text,
    strip_quoted,
)
from ._sniff import IMAGE_TYPES, heic_to_png, sniff_image

__all__ = [
    "IMAGE_TYPES",
    "InboxConfig",
    "MAX_IMAGES",
    "MAX_IMAGE_BYTES",
    "MessageImage",
    "RemoteImageRefused",
    "check_image_url",
    "clean_text",
    "extract_reply_body",
    "extract_message_images",
    "fetch_remote_image",
    "heic_to_png",
    "limit_body",
    "load_inbox_config",
    "plain_text",
    "sniff_image",
    "strip_quoted",
]

# EOF
