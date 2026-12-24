#!/usr/bin/env python3
# File: src/scitex_notification/_html_part/_file_links.py

"""Clickable links to local files and folders in the HTML part of a message.

A reader on Windows opens a folder with one click when the mail names it as a
link. Three written forms become links (see ``_linkify``):

* a Windows path: ``C:\\Users\\x\\Downloads\\dir\\`` or ``U:/home/x/a.pdf``
  -> ``scitex-open:///C:/...``, or ``scitex-open:///b64/...`` when the path needs
  escaping (or ``file:///C:/...``, see ``local_link_scheme``);
* a UNC path: ``\\\\server\\share\\dir`` -> ``file://server/share/dir``;
* a ``file://`` URL: ``file:///C:/Users/x/Downloads/dir/`` (kept a ``file:`` link).

A bare path ends at whitespace, at ``< > " ' ` | * ?``, at a full-width bracket
or at ``、。，．；：！？``; trailing ``. , ; : ! ?`` and an unbalanced closing
``) ] }`` are left outside the link. A path that contains spaces or any of those
characters is written between angle brackets: ``<C:\\My Files\\a b.pdf>``.

A POSIX path (``/home/x/a.pdf``, ``~/a.pdf``) is linked only when the knob
``notification.html.path_map`` maps its prefix to a Windows path
(:mod:`._path_map`); the link then points at that Windows path and the text
stays as written. An http(s) URL ends like a bare path does, except that
``? * |`` belong to it.

Nothing else is linked: no relative path, no unmapped POSIX path, no other
URL scheme, no http(s) URL that carries ``user:password@`` or a
credential-like query parameter.
Every local ``href`` this module builds is ``file://`` or ``scitex-open:///``
followed only by ``A-Z a-z 0-9 _ . ~ - / : %``, so path text cannot break out
of the attribute.
"""

from __future__ import annotations

import base64
import html as _html
import os
import re
from typing import Union
from urllib.parse import quote

from .._local_config import read_config_section
from ._path_map import local_path_map, map_posix_path

__all__ = ["LOCAL_LINK_SCHEMES", "local_link_scheme", "win_path_link"]

#: Schemes a drive-letter path can be linked with; the first is the default.
#: ``scitex-open`` needs a handler registered on the reader's machine;
#: ``file`` needs none, but mail clients often refuse to follow it.
LOCAL_LINK_SCHEMES = ("scitex-open", "file")
_SCHEME_ENV = "SCITEX_NOTIFICATION_LOCAL_LINK_SCHEME"

_HOST = r"[A-Za-z0-9][A-Za-z0-9._-]*"
_DRIVE_PATH = re.compile(r"[A-Za-z]:[\\/]")
_UNC_PATH = re.compile(rf"(?:\\\\|//)({_HOST})[\\/]+([^\\/].*)")
_FILE_URL = re.compile(rf"file://(?:{_HOST})?/")
_SLASHES = re.compile(r"[\\/]+")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")

#: One character of a bare (undelimited) path or ``file://`` URL.
_BARE = r"[^\s<>\"'`|*?（）「」『』【】〔〕［］｛｝〈〉《》、。，．；：！？]"
#: One character of an http(s) URL: as above, but ``? * |`` belong to a URL.
_WEB = _BARE.replace("|*?", "")
#: Userinfo with a password in an http(s) URL; such a URL is never linked.
_USERINFO = re.compile(r"https?://[^/?#\s]*:[^/?#\s]*@")
#: A credential-like parameter in the query or fragment; never linked either.
_SECRET_PARAM = re.compile(
    r"[?&#;](?:[^=&#;]*[_.-])?(?:access|api|auth|private|secret)?"
    r"(?:token|secret|password|passwd|pwd|signature|sig|key|auth|credentials?)"
    r"(?:[_.-][^=&#;]*)?=",
    re.IGNORECASE,
)
_TOKEN = re.compile(
    # <...>: the explicit form, for paths with spaces or bracket characters.
    r"<(?P<angle>(?:[A-Za-z]:[\\/]|\\\\|//|file://|~/|/)(?:[^<>]*[^<>\s])?)>"
    rf"|(?P<web>https?://{_WEB}+)"
    rf"|(?P<file>(?<![A-Za-z0-9])file://{_BARE}+)"
    rf"|(?P<path>(?<![A-Za-z0-9])[A-Za-z]:[\\/]{_BARE}*"
    rf"|(?<![\\A-Za-z0-9])\\\\{_HOST}\\{_BARE}+)"
    # A POSIX path; linked only when the path map covers it.
    rf"|(?P<posix>(?<![A-Za-z0-9:/.~_\\<-])(?:~/|/(?![/\s])){_BARE}+)"
)
_POSIX_START = re.compile(r"(?:~/|/(?!/))")
_OPENING = {")": "(", "]": "[", "}": "{"}

#: First path segment of the opaque ``scitex-open:`` form (no drive is named so).
_B64_MARK = "b64"


def _base64url(text: str) -> str:
    """URL-safe base64 of ``text`` as UTF-8, without ``=`` padding."""
    return base64.urlsafe_b64encode(text.encode("utf-8")).rstrip(b"=").decode("ascii")


def local_link_scheme() -> str:
    """Scheme used for drive-letter paths: ``scitex-open`` unless configured.

    ``SCITEX_NOTIFICATION_LOCAL_LINK_SCHEME`` wins over ``notification.html.
    local_link_scheme`` in config.yaml. ``ValueError`` for an unknown value.
    """
    value = os.environ.get(_SCHEME_ENV) or read_config_section("html").get(
        "local_link_scheme"
    )
    scheme = str(value or LOCAL_LINK_SCHEMES[0]).strip().lower()
    if scheme not in LOCAL_LINK_SCHEMES:
        raise ValueError(
            f"local link scheme {value!r} must be one of {', '.join(LOCAL_LINK_SCHEMES)}"
        )
    return scheme


def win_path_link(
    path: Union[str, "os.PathLike[str]"], scheme: str = "file"
) -> str:
    r"""Return the ``file://`` (or ``scitex-open:``) URL of an absolute Windows path.

    ``C:\Users\x\My Files\報告.pdf`` -> ``file:///C:/Users/x/My%20Files/%E5%A0%B1%E5%91%8A.pdf``
    and ``\\server\share\dir`` -> ``file://server/share/dir``. Forward and back
    slashes are both accepted and repeated separators collapse to one. Spaces,
    non-ASCII characters (as UTF-8) and every reserved character are
    percent-encoded; a trailing separator (a folder) is kept.

    ``scheme="scitex-open"`` gives ``scitex-open:///C:/...``, for a reader whose
    machine has a handler for it; that scheme takes drive-letter paths only.
    A path that would need a percent-escape there (a space, a non-ASCII
    character, a reserved character) is written as
    ``scitex-open:///b64/<base64url of the UTF-8 path, no padding>`` instead:
    mail clients decode percent-escapes before they start the handler
    (Thunderbird turns ``%E5%A0%B1`` back into ``報``), and that form holds
    nothing a client can decode.

    Raises ``ValueError`` for anything that is not a drive-letter path or a UNC
    path with a share (relative paths, POSIX paths, URLs, control characters).
    """
    if scheme not in LOCAL_LINK_SCHEMES:
        raise ValueError(f"scheme must be one of {', '.join(LOCAL_LINK_SCHEMES)}")
    text = os.fspath(path)
    if not isinstance(text, str) or _CONTROL.search(text):
        raise ValueError(f"not a Windows path: {path!r}")
    if _DRIVE_PATH.match(text):
        plain = _SLASHES.sub("/", text[2:])
        rest = quote(plain, safe="/")
        if scheme == "scitex-open" and "%" in rest:
            return f"{scheme}:///{_B64_MARK}/{_base64url(f'{text[0]}:{plain}')}"
        return f"{scheme}:///{text[0]}:{rest}"
    unc = _UNC_PATH.fullmatch(text)
    if unc and scheme != "file":
        raise ValueError(f"a {scheme}: link takes a drive-letter path: {path!r}")
    if unc:
        rest = quote(_SLASHES.sub("/", unc.group(2)), safe="/")
        return f"file://{unc.group(1)}/{rest}"
    raise ValueError(
        f"not an absolute Windows path (C:\\... or \\\\server\\share\\...): {path!r}"
    )


def _href(target: str, scheme: str) -> str:
    """href of a path or ``file://`` URL as written in a message.

    ``scheme`` applies to drive-letter paths; UNC paths and ``file://`` URLs
    stay ``file:`` links.
    """
    if target.startswith("file://"):
        if not _FILE_URL.match(target) or _CONTROL.search(target):
            raise ValueError(f"not a file URL: {target!r}")
        # Keep the author's own %XX escapes; encode everything else.
        return "file://" + quote(target[7:].replace("\\", "/"), safe="/:%")
    return win_path_link(target, scheme if _DRIVE_PATH.match(target) else "file")


def _trim(token: str) -> str:
    """Drop sentence punctuation and unbalanced closing brackets from the end."""
    while token:
        last = token[-1]
        if last in ".,;:!?":
            token = token[:-1]
        elif last in _OPENING and token.count(last) > token.count(_OPENING[last]):
            token = token[:-1]
        else:
            break
    return token


def _linkify(text: str) -> str:
    """Escape ``text`` for HTML; link http(s) URLs and local file paths."""
    scheme = local_link_scheme()
    mappings = local_path_map(strict=False)
    out: list[str] = []
    position = 0
    for match in _TOKEN.finditer(text):
        kind = match.lastgroup
        start = match.start(kind)
        shown = match.group(kind)
        if kind != "angle":
            shown = _trim(shown)
        try:
            if kind == "web":
                if _USERINFO.match(shown) or _SECRET_PARAM.search(shown):
                    continue  # never a link: it carries a credential
                href = shown
            elif _POSIX_START.match(shown):
                mapped = map_posix_path(shown, mappings)
                if mapped is None:
                    continue  # no prefix of the path map covers it
                href = _href(mapped, scheme)
            else:
                href = _href(shown, scheme)
        except ValueError:
            continue  # stays plain text
        out.append(_html.escape(text[position:start], quote=True))
        out.append(
            f'<a href="{_html.escape(href, quote=True)}">'
            f"{_html.escape(shown, quote=True)}</a>"
        )
        position = start + len(shown)
    out.append(_html.escape(text[position:], quote=True))
    return "".join(out)


# EOF
