"""The reply body is never cut by default; a configured cut says so."""

from __future__ import annotations

import email
import email.policy
from email.message import EmailMessage

import pytest

from scitex_notification._inbound import (
    InboxConfig,
    extract_reply_body,
    limit_body,
    load_inbox_config,
    plain_text,
    strip_quoted,
)

AGENT = "agent@scitex.ai"
# About 10k characters of Japanese prose with paragraph breaks.
LONG_JA = "\n\n".join(
    f"第{i}段落：観測データの解析結果について詳しく説明します。"
    "全ての値はスクリプトの出力から得たもので、手入力ではありません。" * 3
    for i in range(1, 56)
)
NOTICE_500 = (
    f"[... truncated: showing the first 500 of {len(LONG_JA)} "
    "characters (notification.inbox.max_body_chars = 500)]"
)


def _parsed(body: str, subtype: str = "plain") -> EmailMessage:
    """Build, serialise to RFC 5322 bytes and parse back, as IMAP would give."""
    msg = EmailMessage()
    msg["From"] = "Operator <operator@example.org>"
    msg["To"] = AGENT
    msg["Subject"] = "Re: [SciTeX-paper] notice"
    msg.set_content(body, subtype=subtype, charset="utf-8")
    return email.message_from_bytes(msg.as_bytes(), policy=email.policy.default)


def _write_config(path, value: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"notification:\n  inbox:\n    max_body_chars: {value}\n", encoding="utf-8"
    )
    return path


# --- no cut by default ------------------------------------------------------


def test_fixture_body_is_about_ten_thousand_characters():
    # Arrange
    minimum = 9500
    # Act
    length = len(LONG_JA)
    # Assert
    assert length > minimum


def test_long_japanese_body_survives_whole_by_default():
    # Arrange
    message = _parsed(LONG_JA)
    # Act
    body = extract_reply_body(message, AGENT, config=InboxConfig())
    # Assert
    assert body == LONG_JA


def test_default_inbox_config_has_no_limit():
    # Arrange
    config = InboxConfig()
    # Act
    limit = config.max_body_chars
    # Assert
    assert limit is None


def test_explicit_null_in_config_file_means_no_cut(tmp_path):
    # Arrange
    path = _write_config(tmp_path / "c.yaml", "null")
    # Act
    body = extract_reply_body(_parsed(LONG_JA), AGENT, config_path=path)
    # Assert
    assert body == LONG_JA


def test_strip_quoted_without_limit_keeps_everything():
    # Arrange
    text = LONG_JA + "\n"
    # Act
    body = strip_quoted(text, AGENT)
    # Assert
    assert body == LONG_JA


# --- a configured limit cuts and reports -----------------------------------


def test_configured_limit_ends_with_notice_and_original_length(tmp_path):
    # Arrange
    path = _write_config(tmp_path / "c.yaml", "500")
    # Act
    body = extract_reply_body(_parsed(LONG_JA), AGENT, config_path=path)
    # Assert
    assert body.rsplit("\n", 1)[1] == NOTICE_500


def test_configured_limit_keeps_the_head_of_the_body(tmp_path):
    # Arrange
    path = _write_config(tmp_path / "c.yaml", "500")
    # Act
    head = extract_reply_body(_parsed(LONG_JA), AGENT, config_path=path)
    # Assert
    assert head.rsplit("\n", 1)[0] == LONG_JA[:500].rstrip()


def test_project_config_is_read(tmp_path):
    # Arrange
    _write_config(tmp_path / ".scitex" / "notification" / "config.yaml", "1000")
    # Act
    config = load_inbox_config(project_root=tmp_path)
    # Assert
    assert config.max_body_chars == 1000


def test_explicit_config_path_overrides_project(tmp_path):
    # Arrange
    _write_config(tmp_path / ".scitex" / "notification" / "config.yaml", "1000")
    explicit = _write_config(tmp_path / "explicit.yaml", "null")
    # Act
    config = load_inbox_config(explicit, project_root=tmp_path)
    # Assert
    assert config.max_body_chars is None


def test_limit_not_reached_leaves_body_unchanged():
    # Arrange
    body = "短い返信"
    # Act
    result = limit_body(body, 10)
    # Assert
    assert result == body


def test_explicit_config_object_wins_over_file(tmp_path):
    # Arrange
    path = _write_config(tmp_path / "c.yaml", "null")
    # Act
    body = extract_reply_body(
        _parsed(LONG_JA), AGENT, config=InboxConfig(200), config_path=path
    )
    # Assert
    assert body.endswith("(notification.inbox.max_body_chars = 200)]")


@pytest.mark.parametrize("bad", ["0", "-3", "'4000'", "true", "1.5"])
def test_invalid_limit_is_refused_loudly(tmp_path, bad):
    # Arrange
    path = _write_config(tmp_path / "c.yaml", bad)
    # Act
    # Assert
    with pytest.raises(ValueError, match="max_body_chars"):
        load_inbox_config(path)


# --- quote / attribution stripping --------------------------------


#: The line that stands for one old line without ``>`` marks.
CUT = "\n[text below the quoted head was not shown (1 line)]"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("OK, go ahead.\n\nOn Mon, 21 Dec 2026, Agent wrote:\n> old", "OK, go ahead."),
        (
            "1b で。\n\n2026年12月21日(月) 10:00 Agent <agent@scitex.ai>:\n> 旧",
            "1b で。",
        ),
        ("了解\n\nAgent のメッセージ:\n> 旧", "了解"),
        ("Yes\n-----Original Message-----\nFrom: x", "Yes"),
        ("Yes\n---------- Forwarded message ---------\nFrom: x", "Yes"),
        ("Yes\n________________________________\nFrom: x", "Yes"),
        ("Yes\nFrom: Agent\nSent: Monday\nTo: op", "Yes"),
        ("はい\n差出人: Agent\n送信日時: 月曜日", "はい"),
        ("はい\n差出人: Agent\n件名: x\n日時: 月曜日\n宛先: op", "はい"),
        ("明日です\n日時: 1月5日 10:00\n場所: 会議室", "明日です\n日時: 1月5日 10:00\n場所: 会議室"),
        (
            "予約をお願いします。\n差出人：担当者\n件名：会議室の予約\n以下の時刻で確定してください。\n日時：1月5日 10:00\n宛先：会議室担当\n利用人数は20名です。",
            "予約をお願いします。\n差出人：担当者\n件名：会議室の予約\n以下の時刻で確定してください。\n日時：1月5日 10:00\n宛先：会議室担当\n利用人数は20名です。",
        ),
        # A writer's own notes with 日時 are kept, also below a 差出人 line or a drawn rule.
        (
            "申請内容\n差出人：担当者\n\n日時：1月5日 10:00\n場所：会議室\n予約をお願いします。",
            "申請内容\n差出人：担当者\n\n日時：1月5日 10:00\n場所：会議室\n予約をお願いします。",
        ),
        (
            "予定は以下です。\n____________\n日時：1月5日 10:00\n場所：会議室\n確定をお願いします。",
            "予定は以下です。\n____________\n日時：1月5日 10:00\n場所：会議室\n確定をお願いします。",
        ),
        # A quoted head may begin with the date.
        ("はい\n日時: 月曜日\n差出人: Agent\n件名: x\n宛先: op\n前の文", "はい" + CUT),
        ("はい\n日時：月曜日\n差出人：Agent\n宛先：op\nCc：x\n件名：x\n\n前の文", "はい" + CUT),
        ("Yes\nDate: Monday\nFrom: Agent\nSubject: x\nTo: op\nold text", "Yes" + CUT),
        ("はい\n____________\n日時: 月曜日\n差出人: Agent\n件名: x\n宛先: op\n前の文", "はい" + CUT),
        # The writer's own date directly above a quoted head stays.
        (
            "日時：1月5日 10:00\n差出人：Agent\n件名：x\n日時：月曜日\n宛先：op\n前の文",
            "日時：1月5日 10:00" + CUT,
        ),
        (
            "日時：1月5日 10:00\n差出人：Agent\n件名：x\n宛先：op\n日時：月曜日\n前の文",
            "日時：1月5日 10:00" + CUT,
        ),
        # The old mail itself may begin with a date, directly below its head.
        ("はい\n差出人: Agent\n件名: x\n日時: 月曜日\n宛先: op\n日時: 火曜日\n前の文", "はい" + CUT),
        # A date first is no head while one of the other three is missing or apart.
        (
            "日時：1月5日 10:00\n件名：会議\n宛先：全員\nお願いします。",
            "日時：1月5日 10:00\n件名：会議\n宛先：全員\nお願いします。",
        ),
        (
            "日時：1月5日 10:00\n差出人：担当者\nこの件です。\n件名：会議\n宛先：全員\nお願いします。",
            "日時：1月5日 10:00\n差出人：担当者\nこの件です。\n件名：会議\n宛先：全員\nお願いします。",
        ),
        ("Yes\n-- \nsignature", "Yes"),
        (
            "> quoted first\n\nreal reply\n> later quote\nmore",
            "> quoted first\nreal reply\n> later quote\nmore",
        ),
        ("Yes\nagent@scitex.ai :\nold", "Yes\n[text below the quoted head was not shown (1 line)]"),
        (
            "Yes\nOn Monday Agent\n<agent@scitex.ai>\nwrote:\nold",
            "Yes\n[text below the quoted head was not shown (1 line)]",
        ),
        ("a\r\nb\tc\u202e\x07", "a\nb    c"),
    ],
)
def test_strip_quoted_cuts_at_quotes_and_attribution(text, expected):
    # Arrange
    mailbox = AGENT
    # Act
    body = strip_quoted(text, mailbox)
    # Assert
    assert body == expected


def test_mailbox_line_only_cut_when_mailbox_given():
    # Arrange
    text = "Yes\nagent@scitex.ai :\nold"
    # Act
    body = strip_quoted(text)
    # Assert
    assert body == text


HTML = (
    "<html><head><style>p{color:red}</style></head><body>"
    "<p>了解しました</p><div>次へ進めてください</div>"
    "<blockquote>On Mon, Agent wrote:</blockquote></body></html>"
)


def test_html_body_drops_style_text():
    # Arrange
    message = _parsed(HTML, subtype="html")
    # Act
    text = plain_text(message)
    # Assert
    assert "color" not in text


def test_html_body_is_converted_and_stripped():
    # Arrange
    message = _parsed(HTML, subtype="html")
    # Act
    body = extract_reply_body(message, AGENT, config=InboxConfig())
    # Assert
    assert body == "了解しました\n次へ進めてください"
