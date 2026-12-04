"""Draft-was-sent matching: normalised subjects plus recipient."""

from __future__ import annotations

from scitex_notification._mail_reader import match_messages, normalize_subject

SENT = [
    {
        "subject": "Re: 【書類提出】2026 年度 汎用ワークフローツールの AI エージェント連携機能整備作業",
        "to": [{"name": "", "address": "yudai.tanaka@riken.jp"}],
        "cc": [{"name": "", "address": "nyusatsu_kobe@ml.riken.jp"}],
        "message_id": "<a@scitex.ai>",
        "draft_id": "",
    },
    {
        "subject": "別件",
        "to": [{"name": "", "address": "yudai.tanaka@riken.jp"}],
        "cc": [],
        "message_id": "<b@scitex.ai>",
        "draft_id": "triage-1",
    },
]


def test_normalize_subject_drops_reply_prefixes_width_and_spacing():
    # Arrange
    subject = "RE: Fwd：　【書類提出】２０２６ 年度"
    # Act
    folded = normalize_subject(subject)
    # Assert
    assert folded == "【書類提出】2026年度"


def test_subject_and_recipient_in_cc_match():
    # Arrange
    query = "【書類提出】2026年度 汎用ワークフローツール"
    # Act
    found = match_messages(SENT, subject=query, to="NYUSATSU_KOBE@ml.riken.jp")
    # Assert
    assert [(m["message_id"], m["matched_by"]) for m in found] == [
        ("<a@scitex.ai>", "subject+recipient")
    ]


def test_wrong_recipient_does_not_match():
    # Arrange
    query = "書類提出"
    # Act
    found = match_messages(SENT, subject=query, to="someone@else.jp")
    # Assert
    assert found == []


def test_draft_id_matches_alone():
    # Arrange
    draft_id = "triage-1"
    # Act
    found = match_messages(SENT, draft_id=draft_id)
    # Assert
    assert [m["matched_by"] for m in found] == ["draft-id"]


def test_nothing_matches_without_subject_or_id():
    # Arrange
    messages = SENT
    # Act
    found = match_messages(messages, to="yudai.tanaka@riken.jp")
    # Assert
    assert found == []
