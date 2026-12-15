"""Receiving documents: drop folder, fax-to-email mail, Maildir; pdf drop round trip."""

import hashlib
import json
import mailbox
from email.message import EmailMessage

import pytest

from scitex_notification._documents import (
    DocumentError,
    TransportProfile,
    receive_documents,
    receive_from_email,
    receive_from_folder,
    send_document,
)

PDF = b"%PDF-1.4\n1 0 obj << /Type /Pages >> endobj\n2 0 obj << /Type /Page >> endobj\n%%EOF\n"


def _fax_mail(pdf=PDF):
    message = EmailMessage()
    message["From"] = "0612345678@fax-gw.example.org"
    message["To"] = "office@example.org"
    message["Subject"] = "FAX received"
    message["Date"] = "Tue, 15 Dec 2026 10:00:00 +0900"
    message.set_content("A FAX arrived.")
    message.add_attachment(pdf, maintype="application", subtype="octet-stream",
                           filename="fax.pdf")  # fmt: skip
    return message


def test_fax_to_email_yields_the_sender_number(tmp_path):
    # Arrange
    message = _fax_mail()
    # Act
    got = receive_from_email(message, transport="fax", store_dir=tmp_path)
    # Assert
    assert [(d.sender, d.received_at, d.pages) for d in got] == [
        ("+81612345678", "2026-12-15T01:00:00+00:00", 1)]  # fmt: skip


def test_received_document_is_kept_unchanged_under_its_hash(tmp_path):
    # Arrange
    message = _fax_mail()
    # Act
    (got,) = receive_from_email(message, transport="fax", store_dir=tmp_path)
    # Assert
    assert (
        open(got.path, "rb").read() == PDF
        and got.sha256 == hashlib.sha256(PDF).hexdigest()
    )


def test_receipt_is_audited(tmp_path):
    # Arrange
    receive_from_email(_fax_mail(), transport="fax", store_dir=tmp_path)
    # Act
    entry = json.loads((tmp_path / "audit.jsonl").read_text().splitlines()[0])
    # Assert
    assert (entry["event"], entry["sha256"]) == (
        "received",
        hashlib.sha256(PDF).hexdigest(),
    )


def test_mail_without_documents_yields_nothing(tmp_path):
    # Arrange
    message = EmailMessage()
    message["From"] = "a@example.org"
    message.set_content("no attachment")
    # Act
    got = receive_from_email(message, store_dir=tmp_path)
    # Assert
    assert got == []


def test_maildir_is_read(tmp_path):
    # Arrange
    box = mailbox.Maildir(tmp_path / "Maildir", create=True)
    box.add(_fax_mail())
    # Act
    got = receive_documents(
        tmp_path / "Maildir", transport="fax", store_dir=tmp_path / "s"
    )
    # Assert
    assert [d.channel for d in got] == ["email"]


def test_drop_folder_round_trip_from_pdf_transport(tmp_path):
    # Arrange
    profile = TransportProfile(name="drop", transport="pdf", backend="drop",
                               drop_dir=str(tmp_path / "drop"))  # fmt: skip
    job = send_document("accounting", text="invoice", profile=profile,
                        store_dir=tmp_path / "out", rate_limit_dir=tmp_path / "r")  # fmt: skip
    # Act
    (got,) = receive_from_folder(tmp_path / "drop", store_dir=tmp_path / "in")
    # Assert
    assert (got.sha256, got.pages) == (job["document_sha256"], job["pages"])


def test_drop_folder_note_gives_the_sender(tmp_path):
    # Arrange
    (tmp_path / "a.pdf").write_bytes(PDF)
    (tmp_path / "a.json").write_text(json.dumps({"sender": "03-1234-5678"}))
    # Act
    (got,) = receive_from_folder(tmp_path, transport="fax", store=False)
    # Assert
    assert got.sender == "+81312345678"


def test_processed_files_are_moved_and_not_received_twice(tmp_path):
    # Arrange
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "a.pdf").write_bytes(PDF)
    receive_from_folder(tmp_path / "in", processed_dir=tmp_path / "done", store=False)
    # Act
    again = receive_from_folder(tmp_path / "in", store=False)
    # Assert
    assert again == []


def test_non_document_file_is_refused(tmp_path):
    # Arrange
    (tmp_path / "fake.pdf").write_bytes(b"not a pdf")
    # Act
    ctx = pytest.raises(DocumentError, match="not a PDF or TIFF")
    # Assert
    with ctx:
        receive_from_folder(tmp_path, store=False)


def test_tiff_pages_are_counted(tmp_path):
    # Arrange
    from PIL import Image

    pages = [Image.new("1", (100, 140), 1) for _ in range(3)]
    pages[0].save(tmp_path / "fax.tif", save_all=True, append_images=pages[1:])
    # Act
    (got,) = receive_from_folder(tmp_path, transport="fax", store=False)
    # Assert
    assert (got.media_type, got.pages) == ("image/tiff", 3)
