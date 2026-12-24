#!/usr/bin/env python3
# File: src/scitex_notification/_html_part/__init__.py

"""The HTML alternative part of a message: notice layout, links, inline code."""

from ._file_links import (
    LOCAL_LINK_SCHEMES,
    _linkify,
    local_link_scheme,
    win_path_link,
)
from ._notice_html import _notice_html
from ._path_map import local_path_map, map_posix_path

__all__ = [
    "LOCAL_LINK_SCHEMES",
    "_linkify",
    "_notice_html",
    "local_link_scheme",
    "local_path_map",
    "map_posix_path",
    "win_path_link",
]

# EOF
