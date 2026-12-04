"""draft-create against a real loopback IMAP server: dry run, APPEND, audit, attachments."""

from __future__ import annotations

import io
import json
import zipfile

import pytest

from scitex_notification._mail_reader import connect_mail_reader
from scitex_notification._mail_writer import create_draft


def _zip_bytes() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("data.csv", "a,b\n1,2\n")
    return buffer.getvalue()


@pytest.fixture
def writer(mailbox):
    host, port, state = mailbox
    client = connect_mail_reader(
        host, port, "me@example.org", "pw", tls=False, write=True
    )
    yield client, state
    client.logout()


@pytest.fixture
def body_file(tmp_path):
    path = tmp_path / "body.txt"
    path.write_text("テスト本文\n", encoding="utf-8")
    return path


def test_dry_run_plans_without_append(writer, body_file, tmp_path):
    # Arrange
    client, state = writer
    # Act
    result = create_draft(
        client,
        "me@example.org",
        "me@example.org",
        "[テスト] x",
        body_file=body_file,
        audit_path=tmp_path / "audit.jsonl",
    )
    # Assert
    assert (result["dry_run"], result["plan"]["folder"], "APPEND" in state.verbs()) == (
        True,
        "Drafts",
        False,
    )


def test_apply_appends_to_drafts_with_draft_flag(writer, body_file, tmp_path):
    # Arrange
    client, state = writer
    # Act
    result = create_draft(
        client,
        "me@example.org",
        "me@example.org",
        "[テスト] x",
        body_file=body_file,
        apply=True,
        audit_path=tmp_path / "audit.jsonl",
    )
    # Assert
    assert (result["uid"], state.folders["Drafts"][0].flags) == (
        1,
        {"\\Draft", "\\Seen"},
    )


def test_apply_writes_an_audit_line(writer, body_file, tmp_path):
    # Arrange
    client, _ = writer
    audit = tmp_path / "audit.jsonl"
    # Act
    create_draft(
        client,
        "me@example.org",
        "me@example.org",
        "[テスト] x",
        body_file=body_file,
        apply=True,
        audit_path=audit,
    )
    line = json.loads(audit.read_text(encoding="utf-8"))
    # Assert
    assert (line["op"], line["folder"], line["uid"], line["subject"]) == (
        "draft-create",
        "Drafts",
        1,
        "[テスト] x",
    )


def test_zip_and_docx_attachments_are_carried(writer, body_file, tmp_path):
    # Arrange
    client, state = writer
    (tmp_path / "data.zip").write_bytes(_zip_bytes())
    (tmp_path / "仕様書.docx").write_bytes(_zip_bytes())  # a DOCX is a ZIP container
    # Act
    create_draft(
        client,
        "me@example.org",
        "me@example.org",
        "s",
        body_file=body_file,
        apply=True,
        attachments=[tmp_path / "data.zip", tmp_path / "仕様書.docx"],
        audit_path=tmp_path / "a.jsonl",
    )
    raw = state.folders["Drafts"][0].raw
    # Assert
    assert (b"application/zip" in raw, b"wordprocessingml.document" in raw) == (
        True,
        True,
    )


def test_executable_disguised_as_zip_is_refused(writer, body_file, tmp_path):
    # Arrange
    client, _ = writer
    (tmp_path / "evil.zip").write_bytes(b"MZ\x90\x00 not a zip")
    # Act
    call = lambda: create_draft(
        client,
        "me@example.org",
        "me@example.org",
        "s",
        body_file=body_file,  # noqa: E731
        attachments=[tmp_path / "evil.zip"],
    )
    # Assert
    with pytest.raises(Exception, match="extension says application/zip"):
        call()
