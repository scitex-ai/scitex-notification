"""build_draft: RFC 5322 bytes from the package MIME builder, plus draft identity."""

from __future__ import annotations

import email
import email.policy
from email.utils import getaddresses

import pytest

from scitex_notification._imap_drafts import (
    DRAFT_ID_HEADER,
    DraftRefused,
    build_draft,
    parse_recipients,
)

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


def _addresses(draft, header="To"):
    """The addr-specs a parser reads from the built message's header."""
    values = [str(v) for v in _parse(draft).get_all(header, [])]
    return [address for _name, address in getaddresses(values)]


def _names(draft, header="To"):
    values = [str(v) for v in _parse(draft).get_all(header, [])]
    return [name for name, _address in getaddresses(values)]


def _raw_header(draft, header="To"):
    """The header as written (unfolded), before any decoding."""
    compat = email.message_from_bytes(draft.raw)
    return str(compat[header]).replace("\n", "")


JAPANESE = "山口 和美 様 <k-yamaguchi@example.org>"
LONG_NAME = "国立研究開発法人産業技術総合研究所" * 4


def test_build_draft_bare_address_round_trips():
    # Arrange
    draft = _build(to="alice@example.org")
    # Act
    addresses = _addresses(draft)
    # Assert
    assert addresses == ["alice@example.org"]


def test_build_draft_ascii_display_name_keeps_the_address():
    # Arrange
    draft = _build(to="Alice Smith <alice@example.org>")
    # Act
    addresses = _addresses(draft)
    # Assert
    assert addresses == ["alice@example.org"]


def test_build_draft_ascii_display_name_keeps_the_name():
    # Arrange
    draft = _build(to="Alice Smith <alice@example.org>")
    # Act
    names = _names(draft)
    # Assert
    assert names == ["Alice Smith"]


def test_build_draft_japanese_display_name_keeps_the_address():
    # Arrange
    draft = _build(to=JAPANESE)
    # Act
    addresses = _addresses(draft)
    # Assert
    assert addresses == ["k-yamaguchi@example.org"]


def test_build_draft_japanese_display_name_keeps_the_name():
    # Arrange
    draft = _build(to=JAPANESE)
    # Act
    names = _names(draft)
    # Assert
    assert names == ["山口 和美 様"]


def test_build_draft_japanese_name_leaves_the_address_outside_the_encoded_word():
    # Arrange
    draft = _build(to=JAPANESE)
    # Act
    written = _raw_header(draft)
    # Assert
    assert written.endswith("?= <k-yamaguchi@example.org>")


def test_build_draft_address_headers_are_ascii_on_the_wire():
    # Arrange
    draft = _build(to=JAPANESE, cc="叶賀先生 <kano@example.org>")
    # Act
    head = draft.raw.split(b"\n\n", 1)[0]
    # Assert
    assert head.isascii()


def test_build_draft_multiple_recipients_round_trip():
    # Arrange
    draft = _build(to=f"{JAPANESE}, bob@example.org, Carol <carol@example.org>")
    # Act
    addresses = _addresses(draft)
    # Assert
    assert addresses == [
        "k-yamaguchi@example.org",
        "bob@example.org",
        "carol@example.org",
    ]


def test_build_draft_accepts_a_list_of_recipients():
    # Arrange
    draft = _build(to=[JAPANESE, "bob@example.org, carol@example.org"])
    # Act
    addresses = _addresses(draft)
    # Assert
    assert addresses == [
        "k-yamaguchi@example.org",
        "bob@example.org",
        "carol@example.org",
    ]


def test_build_draft_quoted_name_with_a_comma_is_one_recipient():
    # Arrange
    draft = _build(to='"Doe, Jane" <jane@example.org>')
    # Act
    addresses = _addresses(draft)
    # Assert
    assert addresses == ["jane@example.org"]


def test_build_draft_long_japanese_name_keeps_the_address():
    # Arrange
    draft = _build(to=f"{LONG_NAME} <a@example.org>")
    # Act
    addresses = _addresses(draft)
    # Assert
    assert addresses == ["a@example.org"]


def test_build_draft_long_japanese_name_folds_within_78_characters():
    # Arrange
    draft = _build(to=f"{LONG_NAME} <a@example.org>")
    # Act
    longest = max(len(line) for line in draft.raw.split(b"\n\n", 1)[0].split(b"\n"))
    # Assert
    assert longest <= 78


def test_build_draft_without_cc_has_no_cc_header():
    # Arrange
    draft = _build()
    # Act
    cc = _parse(draft)["Cc"]
    # Assert
    assert cc is None


def test_build_draft_single_cc_round_trips():
    # Arrange
    draft = _build(cc="bob@example.org")
    # Act
    addresses = _addresses(draft, "Cc")
    # Assert
    assert addresses == ["bob@example.org"]


def test_build_draft_multiple_cc_round_trip():
    # Arrange
    draft = _build(cc=["bob@example.org", "叶賀先生 <kano@example.org>, c@example.org"])
    # Act
    addresses = _addresses(draft, "Cc")
    # Assert
    assert addresses == ["bob@example.org", "kano@example.org", "c@example.org"]


def test_build_draft_cc_japanese_name_is_decoded_back():
    # Arrange
    draft = _build(cc="叶賀先生 <kano@example.org>")
    # Act
    names = _names(draft, "Cc")
    # Assert
    assert names == ["叶賀先生"]


def test_build_draft_cc_does_not_change_to():
    # Arrange
    draft = _build(cc="bob@example.org")
    # Act
    addresses = _addresses(draft)
    # Assert
    assert addresses == ["alice@example.org"]


def test_build_draft_writes_one_to_one_cc_and_no_bcc_header():
    # Arrange
    draft = _build(to=["a@example.org", "b@example.org"], cc="c@example.org")
    # Act
    counts = [len(_parse(draft).get_all(h, [])) for h in ("To", "Cc", "Bcc")]
    # Assert
    assert counts == [1, 1, 0]


def test_build_draft_reports_readable_recipients():
    # Arrange
    draft = _build(to=JAPANESE, cc="bob@example.org")
    # Act
    reported = (draft.to, draft.cc)
    # Assert
    assert reported == (JAPANESE, "bob@example.org")


@pytest.mark.parametrize("field", ["to", "cc"])
@pytest.mark.parametrize(
    "value",
    [
        "山口 和美 様",
        "山口 和美 様 <>",
        "Yamaguchi, Kazumi <k@example.org>",
        "alice@localhost",
        "alice@例え.jp",
        "a@example.org b@example.org",
        "a@example.org; b@example.org",
        "a@example.org,",
        "<a@example.org> <b@example.org>",
        "a@example.org\r\nBcc: x@example.org",
        "Alice\t<a@example.org>",
        ["a@example.org", ""],
    ],
    ids=[
        "name-only",
        "empty-angle",
        "unquoted-comma-name",
        "no-dotted-domain",
        "non-ascii-domain",
        "space-separated",
        "semicolon-separated",
        "trailing-comma",
        "two-angle-addresses",
        "header-injection",
        "control-character",
        "empty-list-item",
    ],
)
def test_build_draft_refuses_a_recipient_without_a_valid_address(field, value):
    # Arrange
    call = lambda: _build(**{field: value})  # noqa: E731
    # Act
    expected = DraftRefused
    # Assert
    with pytest.raises(expected):
        call()


def test_build_draft_refusal_names_the_field():
    # Arrange
    call = lambda: _build(cc="山口 和美 様")  # noqa: E731
    # Act
    expected = r"^cc has a recipient without a valid address"
    # Assert
    with pytest.raises(DraftRefused, match=expected):
        call()


def test_build_draft_refuses_too_many_recipients():
    # Arrange
    many = [f"user{n}@example.org" for n in range(51)]
    # Act
    call = lambda: _build(to=many)  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused):
        call()


def test_parse_recipients_refuses_a_name_with_an_encoded_line_break():
    # Arrange
    value = "=?utf-8?q?x=0D=0AX-Send-Later-At=3A_now?= <a@example.org>"
    # Act
    call = lambda: parse_recipients(value, "cc")  # noqa: E731
    # Assert
    with pytest.raises(DraftRefused, match="display name with control characters"):
        call()


# EOF
