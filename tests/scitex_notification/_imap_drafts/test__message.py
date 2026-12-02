"""build_draft: RFC 5322 bytes from the package MIME builder, plus draft identity."""

from __future__ import annotations

import email
import email.policy

import pytest

from scitex_notification._imap_drafts import DRAFT_ID_HEADER, DraftRefused, build_draft

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _build(**kw):
    args = dict(
        from_addr="owner@example.org",
        to="alice@example.org",
        subject="Re: 見積もり",
        body="ありがとうございます。\n",
    )
    args.update(kw)
    return build_draft(**args)


def _parse(draft):
    return email.message_from_bytes(draft.raw, policy=email.policy.default)


def test_build_draft_sets_from_to_the_mailbox_owner():
    # Arrange
    draft = _build()
    # Act
    sender = _parse(draft)["From"]
    # Assert
    assert sender == "owner@example.org"


def test_build_draft_keeps_a_non_ascii_subject():
    # Arrange
    draft = _build()
    # Act
    subject = _parse(draft)["Subject"]
    # Assert
    assert subject == "Re: 見積もり"


def test_build_draft_keeps_a_non_ascii_body():
    # Arrange
    draft = _build()
    # Act
    body = _parse(draft).get_body(("plain",)).get_content()
    # Assert
    assert body == "ありがとうございます。\n"


def test_build_draft_has_message_id_date_and_draft_id():
    # Arrange
    parsed = _parse(_build(draft_id="t-1"))
    # Act
    present = [parsed[h] is not None for h in ("Message-ID", "Date", DRAFT_ID_HEADER)]
    # Assert
    assert present == [True, True, True]


def test_build_draft_message_id_is_on_the_sender_domain():
    # Arrange
    draft = _build()
    # Act
    domain = draft.message_id.strip("<>").rsplit("@", 1)[1]
    # Assert
    assert domain == "example.org"


def test_build_draft_generates_a_draft_id_when_none_given():
    # Arrange
    first, second = _build(), _build()
    # Act
    ids = {first.draft_id, second.draft_id}
    # Assert
    assert len(ids) == 2


def test_build_draft_reply_carries_threading_headers():
    # Arrange
    parsed = _parse(_build(in_reply_to="<parent@example.org>"))
    # Act
    headers = (parsed["In-Reply-To"], parsed["References"])
    # Assert
    assert headers == ("<parent@example.org>", "<parent@example.org>")


def test_build_draft_attaches_a_pdf_as_an_attachment(tmp_path):
    # Arrange
    pdf = tmp_path / "quote.pdf"
    pdf.write_bytes(PDF)
    parsed = _parse(_build(attachments=[pdf]))
    # Act
    names = [p.get_filename() for p in parsed.iter_attachments()]
    # Assert
    assert names == ["quote.pdf"]


def test_build_draft_with_attachment_is_multipart_mixed(tmp_path):
    # Arrange
    pdf = tmp_path / "quote.pdf"
    pdf.write_bytes(PDF)
    parsed = _parse(_build(attachments=[pdf]))
    # Act
    kind = parsed.get_content_type()
    # Assert
    assert kind == "multipart/mixed"


@pytest.mark.parametrize(
    "kw",
    [
        {"to": "not-an-address"},
        {"to": ""},
        {"to": "a@example.org\r\nBcc: x@example.org"},
        {"subject": "line\r\nBcc: x@example.org"},
        {"from_addr": "owner"},
        {"draft_id": "bad id with spaces"},
        {"draft_id": "-leading-dash"},
        {"in_reply_to": "no-brackets@example.org"},
    ],
    ids=[
        "bad-to",
        "empty-to",
        "header-injection-to",
        "header-injection-subject",
        "bad-from",
        "draft-id-spaces",
        "draft-id-dash",
        "bad-in-reply-to",
    ],
)
def test_build_draft_refuses_bad_input(kw):
    # Arrange
    call = lambda: _build(**kw)  # noqa: E731
    # Act
    expected = DraftRefused
    # Assert
    with pytest.raises(expected):
        call()


def test_build_draft_refuses_a_mislabelled_attachment(tmp_path):
    # Arrange
    fake = tmp_path / "quote.pdf"
    fake.write_bytes(b"MZ not a pdf")
    # Act
    call = lambda: _build(attachments=[fake])  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused):
        call()


# EOF
