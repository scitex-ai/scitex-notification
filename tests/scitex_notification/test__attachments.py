"""Attachments: type sniffing, limits, filename sanitising, MIME layout.

No mocks: real bytes, real files under tmp_path, and real messages built by
the email backend and parsed back with the stdlib parser.
"""

import email
import email.policy
import json
import os
import subprocess
import sys

import pytest

import scitex_notification as stxn
from scitex_notification import (
    MAX_ATTACHMENT_BYTES,
    MAX_ATTACHMENTS,
    Attachment,
    AttachmentError,
    check_attachments,
    load_attachment,
    make_attachment,
    send_with_profile,
)
from scitex_notification._agent_notices import build_agent_notice, deliver_agent_notice
from scitex_notification._attachments import (
    MiB,
    embed_images,
    sanitize_filename,
    sniff_type,
)
from scitex_notification._backends._email import _build_message
from scitex_notification._profiles import Profile

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 24
PDF = b"%PDF-1.7\n" + b"0" * 32
HTML = "<!DOCTYPE html><html><body><h3>DONE</h3></body></html>\n"


def _parse(msg):
    return email.message_from_bytes(msg.as_bytes(), policy=email.policy.default)


def _build(attachments, html_body=HTML):
    return _parse(
        _build_message(
            "ops@example.org",
            "S",
            "plain body\n",
            "agent@example.org",
            html_body=html_body,
            attachments=attachments,
        )
    )


# --- sniffing and per-file checks ---------------------------------------------


@pytest.mark.parametrize(
    "data, expected",
    [
        (PNG, "image/png"),
        (JPEG, "image/jpeg"),
        (WEBP, "image/webp"),
        (PDF, "application/pdf"),
        (b"GIF89a....", None),
        (b"<svg/>", None),
    ],
)
def test_type_is_sniffed_from_the_bytes(data, expected):
    # Arrange
    content = data
    # Act
    sniffed = sniff_type(content)
    # Assert
    assert sniffed == expected


@pytest.mark.parametrize(
    "name, data",
    [("plot.png", JPEG), ("plot.jpg", PNG), ("report.pdf", PNG), ("x.png", PDF)],
)
def test_extension_must_match_the_content(name, data):
    # Arrange
    call = lambda: make_attachment(name, data)  # noqa: E731
    # Act
    expected = "but the extension says"
    # Assert
    with pytest.raises(AttachmentError, match=expected):
        call()


@pytest.mark.parametrize(
    "name, content_type",
    [
        (
            "質問票_別紙様式9.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
        ("data.zip", "application/zip"),
        ("notes.unknownext", "application/octet-stream"),
    ],
)
def test_other_file_types_are_attached_with_their_extension(name, content_type):
    # Arrange
    data = b"PK\x03\x04 office or zip bytes"
    # Act
    attachment = make_attachment(name, data)
    # Assert
    assert (attachment.filename, attachment.content_type, attachment.inline) == (
        name,
        content_type,
        False,
    )


_WITHOUT_A_SYSTEM_LIST = """
import mimetypes
mimetypes.init(files=[])
from scitex_notification._attachments import OFFICE_TYPES, guess_type
print(sum(guess_type(e) == t for e, t in OFFICE_TYPES.items()), len(OFFICE_TYPES))
"""


def test_office_files_are_known_where_the_system_has_no_list():
    # Arrange
    command = [sys.executable, "-c", _WITHOUT_A_SYSTEM_LIST]
    # Act
    known, all_of_them = subprocess.check_output(command, text=True).split()
    # Assert
    assert known == all_of_them


@pytest.mark.parametrize("name", ["page.html", "image.svg", "noext"])
def test_other_types_are_never_shown_inline(name):
    # Arrange
    data = PNG
    # Act
    attachment = make_attachment(name, data)
    # Assert
    assert attachment.inline is False


def test_empty_file_is_rejected():
    # Arrange
    call = lambda: make_attachment("a.png", b"")  # noqa: E731
    # Act
    expected = "file is empty"
    # Assert
    with pytest.raises(AttachmentError, match=expected):
        call()


def test_file_over_ten_mib_is_rejected():
    # Arrange
    data = PNG + b"\x00" * MAX_ATTACHMENT_BYTES
    # Act
    call = lambda: make_attachment("big.png", data)  # noqa: E731
    # Assert
    with pytest.raises(AttachmentError, match="byte limit"):
        call()


@pytest.mark.parametrize(
    "name, content_type, expected",
    [
        ("../../etc/passwd.png", "image/png", "passwd.png"),
        ("C:\\Users\\me\\Fig 1 (final).PNG", "image/png", "Fig_1_final.png"),
        ('a"b\r\nBcc: x.jpeg', "image/jpeg", "a_b_Bcc_x.jpg"),
        ("図1.png", "image/png", "図1.png"),  # any script kept; headers use RFC 2231
        ("..png", "image/png", "attachment.png"),
        ("rtl\u202egnp.pdf", "application/pdf", "rtl_gnp.pdf"),
    ],
)
def test_filenames_are_sanitised(name, content_type, expected):
    # Arrange
    raw = name
    # Act
    clean = sanitize_filename(raw, content_type)
    # Assert
    assert clean == expected


def test_load_attachment_reads_a_regular_file(tmp_path):
    # Arrange
    path = tmp_path / "Figure 1.png"
    path.write_bytes(PNG)
    # Act
    attachment = load_attachment(path)
    # Assert
    assert (attachment.filename, attachment.content_type, attachment.inline) == (
        "Figure_1.png",
        "image/png",
        True,
    )


def test_load_attachment_refuses_a_symlink(tmp_path):
    # Arrange
    target = tmp_path / "real.png"
    target.write_bytes(PNG)
    link = tmp_path / "link.png"
    os.symlink(target, link)
    # Act
    call = lambda: load_attachment(link)  # noqa: E731
    # Assert
    with pytest.raises(AttachmentError, match="cannot open"):
        call()


def test_load_attachment_refuses_an_oversized_file_before_reading(tmp_path):
    # Arrange
    path = tmp_path / "huge.pdf"
    with path.open("wb") as stream:
        stream.write(PDF)
        stream.truncate(MAX_ATTACHMENT_BYTES + 1)
    # Act
    call = lambda: load_attachment(path)  # noqa: E731
    # Assert
    with pytest.raises(AttachmentError, match="byte limit"):
        call()


# --- per-message limits --------------------------------------------------------


def test_more_than_eight_files_is_rejected():
    # Arrange
    items = [make_attachment(f"f{i}.png", PNG) for i in range(MAX_ATTACHMENTS + 1)]
    # Act
    call = lambda: check_attachments(items)  # noqa: E731
    # Assert
    with pytest.raises(AttachmentError, match="exceeds the limit of 8"):
        call()


def test_total_over_twenty_mib_is_rejected():
    # Arrange: three files of 7 MiB each, every one within the per-file limit.
    big = PNG + b"\x00" * (7 * MiB)
    items = [make_attachment(f"f{i}.png", big) for i in range(3)]
    # Act
    call = lambda: check_attachments(items)  # noqa: E731
    # Assert
    with pytest.raises(AttachmentError, match="in total exceeds"):
        call()


def test_every_violation_is_reported_at_once(tmp_path):
    # Arrange
    bad = [tmp_path / "missing.png", Attachment("x.png", "image/png", PDF)]
    # Act
    try:
        check_attachments(bad)
    except AttachmentError as exc:
        violations = exc.violations
    else:
        violations = []
    # Assert
    assert len(violations) == 2


def test_duplicate_names_are_made_unique():
    # Arrange
    items = [make_attachment("plot.png", PNG), make_attachment("PLOT.png", PNG)]
    # Act
    names = [a.filename for a in check_attachments(items)]
    # Assert
    assert names == ["plot.png", "PLOT-2.png"]


# --- MIME layout ---------------------------------------------------------------


def test_images_are_embedded_inline_by_content_id():
    # Arrange
    image = make_attachment("plot.png", PNG)
    # Act
    msg = _build([image])
    html = msg.get_body(("html",)).get_content()
    part = next(p for p in msg.walk() if p.get_content_type() == "image/png")
    # Assert
    assert (
        msg.get_content_type(),
        f'src="cid:{image.content_id}"' in html,
        part["Content-ID"],
        part.get_content_disposition(),
        part.get_payload(decode=True),
    ) == ("multipart/alternative", True, f"<{image.content_id}>", "inline", PNG)


def test_pdf_is_an_ordinary_attachment_next_to_inline_images():
    # Arrange
    items = [make_attachment("plot.jpg", JPEG), make_attachment("report.pdf", PDF)]
    # Act
    msg = _build(items)
    pdf = next(msg.iter_attachments())
    # Assert
    assert (
        msg.get_content_type(),
        [p.get_content_type() for p in msg.iter_parts()],
        pdf.get_filename(),
        pdf.get_payload(decode=True),
    ) == (
        "multipart/mixed",
        ["multipart/alternative", "application/pdf"],
        "report.pdf",
        PDF,
    )


def test_plain_text_part_is_unchanged():
    # Arrange
    items = [make_attachment("plot.webp", WEBP)]
    # Act
    msg = _build(items)
    # Assert
    assert msg.get_body(("plain",)).get_content() == "plain body\n"


def test_without_html_images_are_inline_parts_of_a_mixed_message():
    # Arrange
    items = [make_attachment("plot.png", PNG)]
    # Act
    msg = _build(items, html_body=None)
    parts = list(msg.iter_parts())
    # Assert
    assert (
        msg.get_content_type(),
        [p.get_content_type() for p in parts],
        parts[1].get_content_disposition(),
    ) == ("multipart/mixed", ["text/plain", "image/png"], "inline")


def test_no_attachments_keeps_the_previous_layout():
    # Arrange
    items = None
    # Act
    msg = _build(items)
    # Assert
    assert msg.get_content_type() == "multipart/alternative"


def test_bad_attachment_fails_before_any_message_is_built(tmp_path):
    # Arrange
    script = tmp_path / "evil.png"
    script.write_bytes(b"#!/bin/sh\nrm -rf /\n")
    # Act
    call = lambda: _build([script])  # noqa: E731
    # Assert
    with pytest.raises(AttachmentError, match="not a supported type"):
        call()


def test_html_that_already_references_an_image_is_left_alone():
    # Arrange
    image = make_attachment("plot.png", PNG, content_id="fig1@example.org")
    html = '<html><body><img src="cid:fig1@example.org"></body></html>'
    # Act
    out = embed_images(html, [image])
    # Assert
    assert out == html


def test_notice_html_shows_the_images(tmp_path):
    # Arrange: the real notice template renders the HTML part.
    subject, body = stxn.render_template(
        "notice",
        {
            "kind": "DONE",
            "title": "figures ready",
            "done": ["figure 1"],
            "meta": {"agent": "worker-1", "host": "h", "refs": "#1"},
        },
    )
    html = stxn.render_message_html("notice", subject, body, agent="worker-1")
    image = make_attachment("fig1.png", PNG)
    # Act
    msg = _parse(
        _build_message(
            "o@example.org",
            subject,
            body,
            "a@example.org",
            html_body=html,
            attachments=[image],
        )
    )
    shown = msg.get_body(("html",)).get_content()
    # Assert
    assert shown.index(f"cid:{image.content_id}") < shown.index("</body>")


# --- profiles ------------------------------------------------------------------


def test_send_with_profile_checks_attachments_on_dry_run(tmp_path):
    # Arrange
    path = tmp_path / "fig.png"
    path.write_bytes(PNG)
    profile = Profile(
        name="t",
        from_addr="a@example.org",
        to="o@example.org",
        smtp_host="127.0.0.1",
    )
    # Act
    result = send_with_profile(profile, "S", "B", dry_run=True, attachments=[path])
    # Assert
    assert result["attachments"] == [
        {"filename": "fig.png", "content_type": "image/png", "bytes": len(PNG)}
    ]


def test_send_with_profile_rejects_a_bad_attachment_on_dry_run(tmp_path):
    # Arrange
    path = tmp_path / "fig.png"
    path.write_bytes(PDF)
    profile = Profile(
        name="t", from_addr="a@example.org", to="o@example.org", smtp_host="127.0.0.1"
    )
    # Act
    call = lambda: send_with_profile(  # noqa: E731
        profile, "S", "B", dry_run=True, attachments=[path]
    )
    # Assert
    with pytest.raises(AttachmentError):
        call()


# --- agent-update route -----------------------------------------------------------


def _client(tmp_path):
    """A real executable standing in for the operator client; echoes its argv."""
    client = tmp_path / "send.sh"
    client.write_text(
        '#!/bin/sh\nprintf \'{"status": "dry_run", "argv": "%s"}\\n\' "$*"\n'
    )
    client.chmod(0o700)
    return client


def test_agent_update_forwards_each_attachment_as_absolute_path(tmp_path):
    # Arrange
    fig, pdf = tmp_path / "fig.png", tmp_path / "report.pdf"
    fig.write_bytes(PNG)
    pdf.write_bytes(PDF)
    data = build_agent_notice(title="figures", agent="w1", done=["fig 1"])
    seen = []

    def runner(argv):
        seen.append(argv)
        return subprocess.run(argv, capture_output=True, text=True, check=False)

    # Act
    deliver_agent_notice(
        data,
        event_id="w1:figs:1",
        send_script=_client(tmp_path),
        out=tmp_path / "n.json",
        dry_run=True,
        runner=runner,
        attachments=[fig, pdf],
    )
    argv = seen[0]
    # Assert
    assert [argv[i + 1] for i, a in enumerate(argv) if a == "--attach"] == [
        str(fig.resolve()),
        str(pdf.resolve()),
    ]


def test_agent_update_rejects_a_bad_attachment_before_the_client_runs(tmp_path):
    # Arrange
    bad = tmp_path / "fig.png"
    bad.write_bytes(PDF)
    data = build_agent_notice(title="figures", agent="w1", done=["fig 1"])
    # Act: a runner that returns None would break with AttributeError if the
    # client were ever started, so only the early check can raise this.
    call = lambda: deliver_agent_notice(  # noqa: E731
        data,
        event_id="w1:figs:2",
        send_script=_client(tmp_path),
        out=tmp_path / "n.json",
        dry_run=True,
        runner=lambda argv: None,
        attachments=[bad],
    )
    # Assert
    with pytest.raises(AttachmentError):
        call()


@pytest.fixture
def clitest_profile():
    """Profile ``clitest`` in the real environment, removed afterwards."""
    values = {
        "SCITEX_NOTIFICATION_PROFILE_CLITEST_FROM": "a@example.org",
        "SCITEX_NOTIFICATION_PROFILE_CLITEST_TO": "o@example.org",
        "SCITEX_NOTIFICATION_PROFILE_CLITEST_SMTP_HOST": "127.0.0.1",
    }
    os.environ.update(values)
    yield "clitest"
    for key in values:
        os.environ.pop(key, None)


def test_cli_send_email_reports_attachments_on_dry_run(tmp_path, clitest_profile):
    # Arrange: a profile from the environment, as documented for send-email.
    from click.testing import CliRunner

    from scitex_notification._cli._main import cli

    fig = tmp_path / "fig.png"
    fig.write_bytes(PNG)
    body = tmp_path / "body.txt"
    body.write_text("hello\n")
    args = ["send-email", "-p", clitest_profile, "-s", "S", "-f", str(body)]
    # Act
    result = CliRunner().invoke(cli, [*args, "--attach", str(fig), "--dry-run"])
    # Assert
    assert json.loads(result.output)["attachments"] == [
        {"filename": "fig.png", "content_type": "image/png", "bytes": len(PNG)}
    ]
