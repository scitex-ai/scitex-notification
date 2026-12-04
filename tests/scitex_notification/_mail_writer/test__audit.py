"""The write audit log: JSON lines, 0600, who/when/op/folder/uid/message-id/subject."""

from __future__ import annotations

import json
import stat

from scitex_notification._mail_writer import write_audit


def test_audit_line_carries_identity_fields(tmp_path):
    # Arrange
    path = tmp_path / "w" / "audit.jsonl"
    record = {
        "op": "trash",
        "folder": "Drafts",
        "uid": 3,
        "message_id": "<a@b>",
        "subject": "件名",
    }
    # Act
    write_audit(record, path)
    line = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    # Assert
    assert {"who", "when", "op", "folder", "uid", "message_id", "subject"} <= set(line)


def test_audit_file_is_private(tmp_path):
    # Arrange
    path = tmp_path / "w" / "audit.jsonl"
    # Act
    write_audit({"op": "flag"}, path)
    # Assert
    assert (
        stat.S_IMODE(path.stat().st_mode),
        stat.S_IMODE(path.parent.stat().st_mode),
    ) == (0o600, 0o700)


def test_audit_appends_never_truncates(tmp_path):
    # Arrange
    path = tmp_path / "audit.jsonl"
    write_audit({"op": "move"}, path)
    # Act
    write_audit({"op": "flag"}, path)
    # Assert
    assert [json.loads(x)["op"] for x in path.read_text().splitlines()] == [
        "move",
        "flag",
    ]
