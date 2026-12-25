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


def typed(charset: str, data: bytes):
    head = f'Content-Type: text/plain; charset="{charset}"\r\n'
    return parse_message(
        head.encode() + b"Content-Transfer-Encoding: 8bit\r\n\r\n" + data
    )


LABEL = "資料のパスワード：Xy7-example"


@pytest.mark.parametrize("charset", ["Windows-31J", "x-sjis", "CP932", "ms932"])
def test_japanese_names_of_shift_jis_are_read(charset):
    # Arrange
    message = typed(charset, "①通信試験の件".encode("cp932"))
    # Act
    text = body_text(message)
    # Assert
    assert text == "①通信試験の件"


def test_iso_2022_jp_with_vendor_characters_is_read():
    # Arrange
    data = b"\x1b$B-!\x1b(B \x1b$B;n83\x1b(B"  # row 13, not in plain ISO-2022-JP
    # Act
    text = body_text(typed("ISO-2022-JP", data))
    # Assert
    assert text == "① 試験"


@pytest.mark.parametrize(
    "charset, encoding",
    [
        ("Windows-31J", "cp932"),
        ("x-sjis", "cp932"),
        ("x-unknown", "cp932"),
        ("iso-8859-1", "cp932"),
        ("utf-8", "cp932"),
        ("us-ascii", "euc_jp"),
        ("shift_jis", "utf-8"),
        ("shift_jis", "euc_jp"),
        ("utf-7", "utf-7"),
        ("us-ascii", "iso2022_jp"),
    ],
)
def test_no_character_set_brings_a_password_past_the_filter(charset, encoding):
    # Arrange
    message = typed(charset, LABEL.encode(encoding))
    # Act
    text = body_text(message)
    # Assert
    assert "Xy7-example" not in text


def test_a_text_that_cannot_be_decoded_says_why():
    # Arrange
    message = typed("x-unknown", LABEL.encode("cp932"))
    # Act
    text = body_text(message)
    # Assert
    assert "character set" in text


@pytest.mark.parametrize(
    "html",
    [
        "<p>a</p><style>p {}<p>deadline Friday</p>",
        "<p>a</p><!-- x <p>deadline Friday</p>",
    ],
)
def test_damaged_html_is_not_dropped_without_a_word(html):
    # Arrange
    message = parse_message(b"Content-Type: text/html\r\n\r\n" + html.encode())
    # Act
    text = body_text(message)
    # Assert
    assert "damaged" in text


@pytest.mark.parametrize("kind", ["text/html", "text/calendar"])
def test_another_version_of_the_text_is_named(kind):
    # Arrange
    other = f"Content-Type: {kind}\r\n\r\ndeadline Friday"
    plain = "Content-Type: text/plain\r\n\r\nsee html"
    # Act
    text = body_text(multipart("alternative", plain, other))
    # Assert
    assert kind in text


def test_a_table_with_the_word_is_hidden_as_a_whole():
    # Arrange
    cells = "".join(f"<tr>\r\n\r\n<td><p>{c}</p></td></tr>" for c in "abcdef")
    html = (
        f"<table><tr><td>Password</td></tr>{cells}<tr><td>Xy7-example</td></tr></table>"
    )
    message = parse_message(b"Content-Type: text/html\r\n\r\n" + html.encode())
    # Act
    text = body_text(message)
    # Assert
    assert "Xy7-example" not in text


def test_a_long_text_is_cut_and_says_so():
    # Arrange
    message = typed("utf-8", b"word of text\n" * 20_000)
    # Act
    text = body_text(message)
    # Assert
    assert (len(text) < 60_000, "cut" in text[-200:]) == (True, True)


def test_every_block_of_a_delivery_report_is_kept():
    # Arrange
    report = "Content-Type: message/delivery-status\r\n\r\nA: one\r\n\r\nB: two\r\n"
    # Act
    files = received_files(multipart("report", "\r\nhello", report))
    # Assert
    assert b"B: two" in files[0].data


# EOF
