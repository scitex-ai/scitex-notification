"""Attachments: what is named, under which name, and how it is saved."""

from __future__ import annotations

import stat

import pytest

from scitex_notification._client_mail import (
    ReadRefused,
    ReceivedFile,
    body_text,
    parse_message,
    received_files,
    save_files,
)

BOUNDARY = 'Content-Type: multipart/{}; boundary="b"\r\n\r\n'


def multipart(kind: str, *parts: str):
    body = "".join(f"--b\r\n{part}\r\n" for part in parts) + "--b--\r\n"
    return parse_message((BOUNDARY.format(kind) + body).encode())


def attached(name: str) -> str:
    return (
        f"Content-Type: application/pdf\r\nContent-Disposition: attachment; "
        f'filename="{name}"\r\n\r\n%PDF-1'
    )


@pytest.mark.parametrize(
    "name, safe",
    [
        ("offer.pdf", "offer.pdf"),
        ("../../.bashrc", "attachment"),
        ("/etc/passwd", "passwd"),
        ("C:\\x\\run.EXE", "run.exe"),
        ("=?utf-8?B?6LOH5paZLnBkZg==?=", "資料.pdf"),
        ("..", "attachment"),
    ],
)
def test_an_attachment_gets_a_safe_name(name, safe):
    # Arrange
    message = multipart("mixed", "\r\nhello", attached(name.replace("\\", "\\\\")))
    # Act
    files = received_files(message)
    # Assert
    assert [f.filename for f in files] == [safe]


def test_equal_names_are_told_apart():
    # Arrange
    message = multipart("mixed", "\r\nhi", attached("a.pdf"), attached("A.pdf"))
    # Act
    names = [f.filename for f in received_files(message)]
    # Assert
    assert names == ["a.pdf", "A-2.pdf"]


def test_the_html_twin_of_the_text_is_no_attachment():
    # Arrange
    html = "Content-Type: text/html\r\n\r\n<p>hello</p>"
    message = multipart("alternative", "Content-Type: text/plain\r\n\r\nhello", html)
    # Act
    files = received_files(message)
    # Assert
    assert files == []


def test_a_forwarded_mail_is_one_file():
    # Arrange
    inner = "Content-Type: message/rfc822\r\n\r\nSubject: inner\r\n\r\ntext"
    # Act
    files = received_files(multipart("mixed", "\r\nhello", inner))
    # Assert
    assert (files[0].filename, b"Subject: inner" in files[0].data) == (
        "attachment.eml",
        True,
    )


def test_a_password_in_an_html_table_is_hidden():
    # Arrange
    raw = (
        b"Content-Type: text/html\r\n\r\n<tr><td>Password</td><td>Xy7-example</td></tr>"
    )
    # Act
    text = body_text(parse_message(raw))
    # Assert
    assert "Xy7-example" not in text


def test_files_are_private(tmp_path):
    # Arrange
    files = [ReceivedFile("a.pdf", "application/pdf", b"x")]
    # Act
    folder, _, _ = save_files(files, tmp_path / "saved", "case-1-1")
    # Assert
    assert [
        stat.S_IMODE(path.stat().st_mode) for path in (folder, folder / "a.pdf")
    ] == [0o700, 0o600]


def test_a_file_over_the_limit_is_left_out_and_named(tmp_path):
    # Arrange
    big = ReceivedFile("big.zip", "application/zip", bytes(10 * 1024 * 1024 + 1))
    small = ReceivedFile("small.txt", "text/plain", b"x")
    # Act
    folder, _, left = save_files([big, small], tmp_path / "saved", "case-1-1")
    # Assert
    assert ([p.name for p in folder.iterdir()], left) == (["small.txt"], [big])


def test_a_save_folder_others_can_write_is_refused(tmp_path):
    # Arrange
    folder = tmp_path / "saved"
    folder.mkdir()
    folder.chmod(0o777)
    files = [ReceivedFile("a.pdf", "application/pdf", b"x")]
    # Act
    # Assert
    with pytest.raises(ReadRefused, match="others can write"):
        save_files(files, folder, "case-1-1")


def test_a_save_folder_that_is_a_link_is_refused(tmp_path):
    # Arrange
    (tmp_path / "real").mkdir()
    (tmp_path / "saved").symlink_to(tmp_path / "real")
    files = [ReceivedFile("a.pdf", "application/pdf", b"x")]
    # Act
    # Assert
    with pytest.raises(ReadRefused, match="cannot be used"):
        save_files(files, tmp_path / "saved", "case-1-1")


# EOF
