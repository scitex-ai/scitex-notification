#!/usr/bin/env python3
"""Fetch one remote image referenced by a trusted message, under strict limits.

Mail apps often keep a pasted web image as ``<img src="https://...">`` and
show only its alt text ("View image") in the plain-text part, so the picture
is not inside the message at all. :func:`fetch_remote_image` retrieves such
an image for a caller that has already decided the message is trusted:

* ``https`` on port 443 only; every redirect is checked the same way (at most 3);
* the host must resolve only to public addresses (no loopback, private,
  link-local or reserved ranges), checked before each connection;
* no cookies, no credentials, a generic User-Agent, a 20 s timeout;
* at most ``max_bytes`` are read; the bytes must be an allowed image type
  by content (:func:`sniff_image`), whatever the server claims.
"""

from __future__ import annotations

import ipaddress
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

from ._sniff import sniff_image

MAX_REDIRECTS = 3
TIMEOUT = 20
USER_AGENT = "scitex-notification-image-fetch"


class RemoteImageRefused(Exception):
    """The URL or its response is not an acceptable remote image."""


def _public_host(host: str, resolve: Callable = socket.getaddrinfo) -> None:
    try:
        infos = resolve(host, 443, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError) as exc:
        raise RemoteImageRefused(f"{host}: does not resolve") from exc
    addresses = {info[4][0] for info in infos}
    if not addresses:
        raise RemoteImageRefused(f"{host}: does not resolve")
    for address in addresses:
        if not ipaddress.ip_address(address.split("%")[0]).is_global:
            raise RemoteImageRefused(f"{host}: resolves to a non-public address")


def check_image_url(url: str, resolve: Callable = socket.getaddrinfo) -> str:
    """Return the host of an acceptable image URL; raise RemoteImageRefused."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https":
        raise RemoteImageRefused(f"{parts.scheme or '?'}: only https is fetched")
    if parts.username or parts.password:
        raise RemoteImageRefused("URLs with credentials are not fetched")
    if parts.port not in (None, 443):
        raise RemoteImageRefused(f"port {parts.port}: only 443 is fetched")
    host = parts.hostname or ""
    if not host:
        raise RemoteImageRefused("URL has no host")
    _public_host(host, resolve)
    return host


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_image_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_remote_image(url: str, max_bytes: int) -> bytes:
    """The image bytes at ``url``; RemoteImageRefused for anything else."""
    check_image_url(url)
    opener = urllib.request.build_opener(_CheckedRedirect)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            declared = response.headers.get("Content-Length")
            if declared and declared.isdigit() and int(declared) > max_bytes:
                raise RemoteImageRefused(f"{declared} bytes: over {max_bytes} bytes")
            data = response.read(max_bytes + 1)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise RemoteImageRefused(f"download failed ({type(exc).__name__})") from exc
    if len(data) > max_bytes:
        raise RemoteImageRefused(f"over {max_bytes} bytes")
    if sniff_image(data) is None:
        raise RemoteImageRefused("content is not an allowed image type")
    return data


# EOF
