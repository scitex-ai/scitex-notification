#!/usr/bin/env python3
# File: src/scitex_notification/_html_part/_path_map.py

"""Map a POSIX path of the sending host to the Windows path the reader sees.

An agent on a Linux host writes ``/home/x/proj/report.pdf``; the reader opens
the same tree on Windows as ``U:\\home\\x\\proj\\report.pdf``. The knob
``notification.html.path_map`` says which POSIX prefixes are visible there
and under which Windows prefix::

    notification:
      html:
        path_map:
          - {from: /home/x, to: 'U:\\home\\x'}
          - {from: /data/share, to: '\\\\nas01\\share', hosts: [compute-*]}

``hosts`` (optional globs on the sending host's name) limits an entry to the
hosts where that tree really is the one the reader sees. Only a path under a
mapped prefix is linked; every other POSIX path stays plain text. The knob is
read from ``notice-filing.yaml`` (shared) and ``config.yaml`` (host-private) in the
user config root, then the project config and ``SCITEX_NOTIFICATION_CONFIG``.
"""

from __future__ import annotations

import fnmatch
import os
import posixpath
import re
import socket
from typing import Any, Mapping, Sequence

from .._local_config import read_config_section

__all__ = ["local_path_map", "map_posix_path"]

_WIN_PREFIX = re.compile(r"(?:[A-Za-z]:[\\/]|\\\\[A-Za-z0-9][A-Za-z0-9._-]*\\[^\\/])")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _entry(raw: Any, index: int) -> tuple[str, str, tuple[str, ...]]:
    if not isinstance(raw, Mapping):
        raise ValueError(f"path_map[{index}] must be a mapping with 'from' and 'to'")
    unknown = set(raw) - {"from", "to", "hosts"}
    if unknown:
        raise ValueError(f"path_map[{index}] has unknown keys {sorted(unknown)}")
    source, target = str(raw.get("from") or ""), str(raw.get("to") or "")
    if not source.startswith("/") or _CONTROL.search(source):
        raise ValueError(f"path_map[{index}].from must be an absolute POSIX path")
    if not _WIN_PREFIX.match(target) or _CONTROL.search(target):
        raise ValueError(
            f"path_map[{index}].to must be a Windows path (C:\\... or \\\\server\\share)"
        )
    hosts = raw.get("hosts") or ()
    if isinstance(hosts, str):
        hosts = (hosts,)
    source = posixpath.normpath(source)
    return source, target.rstrip("\\/"), tuple(str(host) for host in hosts)


def local_path_map(
    strict: bool = True, host: str | None = None
) -> list[tuple[str, str]]:
    """``(posix prefix, windows prefix)`` pairs that apply on this host.

    Longest POSIX prefix first. ``strict=False`` skips an entry that cannot be
    used instead of raising ``ValueError`` (rendering a message must not fail
    on a knob typo); ``host`` defaults to this machine's host name.
    """
    raw = read_config_section("html").get("path_map") or []
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        if strict:
            raise ValueError("notification.html.path_map must be a list")
        return []
    host = socket.gethostname() if host is None else host
    pairs = []
    for index, item in enumerate(raw):
        try:
            source, target, hosts = _entry(item, index)
        except ValueError:
            if strict:
                raise
            continue
        if hosts and not any(fnmatch.fnmatchcase(host, glob) for glob in hosts):
            continue
        pairs.append((source, target))
    return sorted(pairs, key=lambda pair: len(pair[0]), reverse=True)


def map_posix_path(
    path: str,
    mappings: Sequence[tuple[str, str]],
    home: str | None = None,
) -> str | None:
    r"""The Windows path for ``path``, or ``None`` when no prefix covers it.

    ``~/a`` is read against ``home`` (default: this user's home directory).
    ``.`` and ``..`` segments are resolved before the prefix is compared, so
    ``/home/x/../y`` is judged as ``/home/y``. A trailing ``/`` (a folder) is
    kept as a trailing ``\``.
    """
    if not path or _CONTROL.search(path):
        return None
    if path == "~" or path.startswith("~/"):
        base = os.path.expanduser("~") if home is None else home
        path = base.rstrip("/") + path[1:]
    if not path.startswith("/") or path.startswith("//"):
        return None
    folder = path.endswith("/")
    resolved = posixpath.normpath(path)
    for source, target in mappings:
        if resolved == source:
            rest = ""
        elif source == "/" or resolved.startswith(source + "/"):
            rest = resolved[len(source.rstrip("/")) :]
        else:
            continue
        mapped = target + rest.replace("/", "\\")
        return mapped + "\\" if folder or not rest else mapped
    return None


# EOF
