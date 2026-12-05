#!/usr/bin/env python3
# File: src/scitex_notification/_html_part/__init__.py

"""The HTML alternative part of a message: notice layout, links, inline code."""

from ._file_links import _linkify, win_path_link
from ._notice_html import _notice_html

__all__ = ["_linkify", "_notice_html", "win_path_link"]

# EOF
