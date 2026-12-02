"""The remote image fetcher refuses anything but public https before connecting."""

from __future__ import annotations

import socket

import pytest

from scitex_notification._inbound import (
    RemoteImageRefused,
    check_image_url,
    fetch_remote_image,
)


def public(host, port, proto=0):
    """A resolver answer naming one public address (documentation range is not)."""
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", 443))]


@pytest.mark.parametrize(
    "url",
    [
        "http://media.example.com/a.png",
        "ftp://media.example.com/a.png",
        "https://user:pw@media.example.com/a.png",
        "https://media.example.com:8443/a.png",
        "https:///a.png",
        "data:image/png;base64,AAAA",
    ],
)
def test_non_https_or_unusual_urls_are_refused(url):
    # Arrange
    target = url
    # Act
    call = lambda: check_image_url(target, resolve=public)  # noqa: E731
    # Assert
    with pytest.raises(RemoteImageRefused):
        call()


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1/a.png",
        "https://localhost/a.png",
        "https://10.0.0.5/a.png",
        "https://169.254.169.254/latest/meta-data",
        "https://[::1]/a.png",
    ],
)
def test_non_public_hosts_are_refused(url):
    # Arrange: resolved by the real resolver; these never need the network
    target = url
    # Act
    call = lambda: check_image_url(target)  # noqa: E731
    # Assert
    with pytest.raises(RemoteImageRefused):
        call()


def test_public_https_url_is_accepted():
    # Arrange
    url = "https://media.example.com/img/a.png?x=1"
    # Act
    host = check_image_url(url, resolve=public)
    # Assert
    assert host == "media.example.com"


def test_fetch_refuses_loopback_before_connecting():
    # Arrange
    url = "https://127.0.0.1/a.png"
    # Act
    call = lambda: fetch_remote_image(url, 1024)  # noqa: E731
    # Assert
    with pytest.raises(RemoteImageRefused):
        call()


# EOF
