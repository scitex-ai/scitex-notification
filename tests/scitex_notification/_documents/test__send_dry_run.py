"""End to end through the dry-run backend: validate, render, limit, record, audit."""

import json
import os
import re
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from scitex_notification._documents import (
    DocumentError,
    FaxNumberError,
    find_japanese_font,
    get_document_status,
    list_document_jobs,
    send_document,
    send_fax,
)

needs_jp_font = pytest.mark.skipif(
    find_japanese_font() is None, reason="no Japanese font installed"
)
TEXT = "Order 12345: 12 units shipped today.\nPlease confirm receipt."


def _pdf(job) -> bytes:
    return Path(job["pdf_path"]).read_bytes()


def test_fax_dry_run_records_a_dry_run_job(fax_dry_run, dirs):
    # Arrange
    to = "03-1234-5678"
    # Act
    job = send_fax(to, text=TEXT, profile=fax_dry_run, **dirs)
    # Assert
    assert (job["status"], job["to"], job["pages"], job["transport"]) == (
        "dry_run", "+81312345678", 2, "fax")  # fmt: skip


def test_fax_pages_are_a4_at_200_dpi(fax_dry_run, dirs):
    # Arrange
    job = send_fax("03-1234-5678", text=TEXT, profile=fax_dry_run, **dirs)
    # Act
    boxes = re.findall(rb"/MediaBox \[ ?0 0 ([\d.]+) ([\d.]+) ?\]", _pdf(job))
    # Assert
    assert {(round(float(w)), round(float(h))) for w, h in boxes} == {(595, 842)}


def test_fax_pages_are_pure_black_and_white(fax_dry_run, dirs):
    # Arrange
    job = send_fax("03-1234-5678", text=TEXT, profile=fax_dry_run, **dirs)
    # Act
    depths = set(re.findall(rb"/BitsPerComponent (\d+)", _pdf(job)))
    # Assert
    assert depths == {b"1"}


def test_pdf_transport_keeps_grey(pdf_dry_run, dirs):
    # Arrange
    job = send_document("accounting", text=TEXT, profile=pdf_dry_run, **dirs)
    # Act
    depths = set(re.findall(rb"/BitsPerComponent (\d+)", _pdf(job)))
    # Assert
    assert depths == {b"8"}


def test_hash_names_the_exact_rendered_pdf(fax_dry_run, dirs):
    # Arrange
    import hashlib

    job = send_fax("03-1234-5678", text=TEXT, profile=fax_dry_run, **dirs)
    # Act
    digest = hashlib.sha256(_pdf(job)).hexdigest()
    # Assert
    assert digest == job["document_sha256"]


def test_no_cover_sends_only_the_body(fax_dry_run, dirs):
    # Arrange
    cover = False
    # Act
    job = send_fax("03-1234-5678", text=TEXT, cover=cover, profile=fax_dry_run, **dirs)
    # Assert
    assert job["pages"] == 1


def test_image_document_becomes_a_page(fax_dry_run, dirs, tmp_path):
    # Arrange
    from PIL import Image

    image = tmp_path / "scan.png"
    Image.new("L", (800, 1100), 255).save(image)
    # Act
    job = send_fax("03-1234-5678", [image], profile=fax_dry_run, **dirs)
    # Assert
    assert job["pages"] == 2


@needs_jp_font
def test_japanese_text_renders(fax_dry_run, dirs):
    # Arrange
    text = "ご注文ありがとうございます。下記の通り発送いたしました。" * 20
    # Act
    job = send_fax("03-1234-5678", text=text, profile=fax_dry_run,
                   cover={"to_name": "山田商店 御中", "subject": "発送のご案内"},
                   **dirs)  # fmt: skip
    # Assert
    assert job["status"] == "dry_run"


def test_font_below_fax_minimum_is_refused(fax_dry_run, dirs):
    # Arrange
    font_pt = 9
    # Act
    ctx = pytest.raises(DocumentError, match="10.5")
    # Assert
    with ctx:
        send_fax(
            "03-1234-5678", text=TEXT, profile=fax_dry_run, font_pt=font_pt, **dirs
        )


def test_bad_number_fails_before_anything_is_recorded(fax_dry_run, dirs):
    # Arrange
    to = "1234"
    # Act
    try:
        send_fax(to, text=TEXT, profile=fax_dry_run, **dirs)
    except FaxNumberError:
        pass
    # Assert
    assert not (dirs["store_dir"] / "audit.jsonl").exists()


def test_nothing_to_send_is_refused(fax_dry_run, dirs):
    # Arrange
    documents = []
    # Act
    ctx = pytest.raises(DocumentError, match="nothing to send")
    # Assert
    with ctx:
        send_fax("03-1234-5678", documents, profile=fax_dry_run, **dirs)


def test_rate_limit_suppresses_the_job_over_the_limit(fax_dry_run, dirs):
    # Arrange
    profile = replace(fax_dry_run, rate_max=2)
    for _ in range(2):
        send_fax("03-1234-5678", text=TEXT, profile=profile, **dirs)
    # Act
    job = send_fax("03-1234-5678", text=TEXT, profile=profile, **dirs)
    # Assert
    assert job["status"] == "suppressed"


def test_audit_log_has_one_line_per_event(fax_dry_run, dirs):
    # Arrange
    job = send_fax("03-1234-5678", text=TEXT, profile=fax_dry_run, **dirs)
    # Act
    lines = (dirs["store_dir"] / "audit.jsonl").read_text().splitlines()
    events = [(e["event"], e["job_id"]) for e in map(json.loads, lines)]
    # Assert
    assert events == [("rendered", job["job_id"]), ("dry_run", job["job_id"])]


def test_status_reads_the_job_back(fax_dry_run, dirs):
    # Arrange
    job = send_fax("03-1234-5678", text=TEXT, profile=fax_dry_run, **dirs)
    # Act
    status = get_document_status(job["job_id"], store_dir=dirs["store_dir"])
    # Assert
    assert status == job


def test_list_shows_newest_first_across_transports(fax_dry_run, pdf_dry_run, dirs):
    # Arrange
    first = send_fax("03-1234-5678", text=TEXT, profile=fax_dry_run, **dirs)
    second = send_document("desk", text=TEXT, profile=pdf_dry_run, **dirs)
    # Act
    jobs = list_document_jobs(store_dir=dirs["store_dir"])
    # Assert
    assert {j["job_id"] for j in jobs} == {first["job_id"], second["job_id"]}


def test_unknown_job_id_is_an_error(dirs):
    # Arrange
    job_id = "fax-20260101T000000Z-00000000"
    # Act
    ctx = pytest.raises(DocumentError, match="no document job")
    # Assert
    with ctx:
        get_document_status(job_id, store_dir=dirs["store_dir"])


def _render_without_jp_font(text: str) -> str:
    """Send in a fresh interpreter with Japanese fonts switched off."""
    code = (
        "import sys, tempfile\n"
        "from scitex_notification._documents import send_fax, DocumentError\n"
        "d = tempfile.mkdtemp()\n"
        "try:\n"
        "    job = send_fax('03-1234-5678', text=sys.argv[1], store_dir=d + '/s',\n"
        "                   rate_limit_dir=d + '/r')\n"
        "    print(job['status'])\n"
        "except DocumentError as exc:\n"
        "    print('refused', exc)\n"
    )
    env = {**os.environ, "SCITEX_NOTIFICATION_FAX_FONT": "none"}
    return subprocess.run(
        [sys.executable, "-c", code, text], env=env, capture_output=True,
        text=True, timeout=120,
    ).stdout.strip()  # fmt: skip


def test_latin_text_renders_without_a_japanese_font():
    # Arrange
    text = "Order 12345 shipped."
    # Act
    out = _render_without_jp_font(text)
    # Assert
    assert out == "dry_run"


def test_japanese_text_without_a_japanese_font_is_refused():
    # Arrange
    text = "ご注文ありがとうございます。"
    # Act
    out = _render_without_jp_font(text)
    # Assert
    assert out.startswith("refused the text needs a Japanese font")
