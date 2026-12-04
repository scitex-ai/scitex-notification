"""Attachment filename sanitising and private, exclusive file writes."""

from __future__ import annotations

import stat

import pytest

from scitex_notification._mail_reader import sanitize_filename
from scitex_notification._mail_reader._save import private_dir, store_attachment


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("../../etc/passwd", "passwd"),
        ("..\\..\\Windows\\evil.bat", "evil.bat"),
        ("‮gpj.exe", "gpj.exe"),  # right-to-left override stripped
        (".bashrc", "bashrc"),
        ("a\x00b\r\nc.pdf", "abc.pdf"),
        ("re:port<1>?.pdf", "re_port_1__.pdf"),
        ("..", "attachment.bin"),
        ("", "attachment.bin"),
        ("公開見積競争説明書.pdf", "公開見積競争説明書.pdf"),
    ],
)
def test_sanitize_filename_returns_one_safe_component(raw, expected):
    # Arrange
    name = raw
    # Act
    safe = sanitize_filename(name)
    # Assert
    assert safe == expected


def test_long_name_is_truncated_keeping_extension():
    # Arrange
    name = "説" * 200 + ".pdf"
    # Act
    safe = sanitize_filename(name)
    # Assert
    assert safe.endswith(".pdf") and len(safe.encode()) <= 180


def test_private_dir_and_file_modes(tmp_path):
    # Arrange
    directory = private_dir(tmp_path / "a" / "b")
    # Act
    path = store_attachment(directory, "x.pdf", b"%PDF")
    # Assert
    assert (
        stat.S_IMODE(directory.stat().st_mode),
        stat.S_IMODE(path.stat().st_mode),
    ) == (0o700, 0o600)


def test_same_content_is_reused_and_different_content_gets_suffix(tmp_path):
    # Arrange
    directory = private_dir(tmp_path / "m")
    first = store_attachment(directory, "x.pdf", b"one")
    # Act
    names = [
        store_attachment(directory, "x.pdf", b"one").name,
        store_attachment(directory, "x.pdf", b"two").name,
    ]
    # Assert
    assert [first.name, *names] == ["x.pdf", "x.pdf", "x-2.pdf"]


def test_symlink_in_place_of_a_file_is_never_followed(tmp_path):
    # Arrange
    directory = private_dir(tmp_path / "m")
    target = tmp_path / "outside.txt"
    target.write_bytes(b"keep")
    (directory / "x.pdf").symlink_to(target)
    # Act
    path = store_attachment(directory, "x.pdf", b"new")
    # Assert
    assert (path.name, target.read_bytes()) == ("x-2.pdf", b"keep")
