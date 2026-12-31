"""Exercise the public draft length command with synthetic text."""

import pytest
from click.testing import CliRunner

from scitex_notification._cli import main


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("あ" * 10, (0, "OK（本文10字、1行）\n")),
        ("あ" * 11, (1, "本文は11字なので、10字以内に短くしてください。\n")),
        ("a" * 20, (0, "OK（本文20字、1行）\n")),
        ("a" * 21, (1, "本文は21字なので、20字以内に短くしてください。\n")),
        (
            "資料です。\n\n承知しました。",
            (1, "本文は12字なので、10字以内に短くしてください。\n"),
        ),
        ("確認\n\n受領\n報告", (1, "本文は3行なので、2行以内に短くしてください。\n")),
        (
            "確認\n\n## 概要",
            (1, "見出しや太字の記号を外し、普通の文にしてください。\n"),
        ),
        ("確認\n**速報**", (1, "見出しや太字の記号を外し、普通の文にしてください。\n")),
        ("確認\n> " + "あ" * 100, (0, "OK（本文2字、1行）\n")),
        ("確認\nOn Tue, Example wrote:\n" + "あ" * 100, (0, "OK（本文2字、1行）\n")),
        (
            "確認\n2026年12月1日 10:00 例 <a@example.invalid>：\n" + "あ" * 100,
            (0, "OK（本文2字、1行）\n"),
        ),
        ("確認\n-- \n" + "あ" * 100, (0, "OK（本文2字、1行）\n")),
        (
            "2027年1月1日 10:00 の件：\n" + "あ" * 9,
            (1, "本文は28字なので、10字以内に短くしてください。\n"),
        ),
        (
            "今日書きました\n" + "あ" * 9,
            (1, "本文は16字なので、10字以内に短くしてください。\n"),
        ),
        (
            "2027年1月1日の件：\n" + "あ" * 9,
            (1, "本文は21字なので、10字以内に短くしてください。\n"),
        ),
        (
            "> 質問\n" + "あ" * 11,
            (1, "本文は11字なので、10字以内に短くしてください。\n"),
        ),
        ("確認\n株式会社みほん\n代表取締役 例\na@example.invalid", (0, "OK（本文2字、1行）\n")),
    ],
)
def test_check_length_counts_only_authored_draft_text(body, expected):
    # Arrange
    args = [
        "client-mail",
        "check-length",
        "-",
        "--max-characters",
        "10",
        "--max-ascii-characters",
        "20",
        "--max-lines",
        "2",
    ]
    # Act
    result = CliRunner().invoke(main, args, input=body)
    # Assert
    assert (result.exit_code, result.output) == expected


def test_check_length_rejects_non_utf8_file_without_echoing_it(tmp_path):
    # Arrange
    path = tmp_path / "fixture.txt"
    path.write_bytes(b"fixture \xff")
    args = ["client-mail", "check-length", str(path), "--max-characters", "20"]
    # Act
    result = CliRunner().invoke(main, args)
    # Assert
    assert (result.exit_code, result.output) == (
        2,
        "下書きをUTF-8のテキストとして読み込めません。\n",
    )
