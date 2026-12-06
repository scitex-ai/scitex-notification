"""POSIX paths of the sending host become links to the reader's Windows path."""

from __future__ import annotations

import base64

import pytest

from scitex_notification._html_part import _linkify, local_path_map, map_posix_path

MAP = [("/home/x", r"U:\home\x")]
KNOB = """
notification:
  html:
    path_map:
      - {from: /home/x, to: 'U:\\home\\x'}
      - {from: /home/x/proj/big, to: 'D:\\big'}
      - {from: /srv/only-there, to: 'S:\\srv', hosts: [other-host-*]}
"""


def _b64(path):
    payload = base64.urlsafe_b64encode(path.encode("utf-8")).rstrip(b"=").decode()
    return f"scitex-open:///b64/{payload}"


@pytest.fixture
def knob(tmp_path):
    """Write the shared knob file of the isolated user config root; return it."""
    path = tmp_path / "scitex" / "notification" / "notice-filing.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(KNOB, encoding="utf-8")
    return path


def _links(page, parse_html):
    return [(a.attrs["href"], a.text()) for a in parse_html(page).find_all("a")]


# --- map_posix_path ---------------------------------------------------------------


@pytest.mark.parametrize(
    "path, expected",
    [
        ("/home/x/proj/a.pdf", r"U:\home\x\proj\a.pdf"),
        ("/home/x/proj/mail/", "U:\\home\\x\\proj\\mail\\"),
        ("/home/x", "U:\\home\\x\\"),
        ("/home/x/proj/../docs/a.md", r"U:\home\x\docs\a.md"),
        ("/home/x/見積 (final).pdf", r"U:\home\x\見積 (final).pdf"),
    ],
)
def test_a_covered_path_maps_to_its_windows_path(path, expected):
    # Arrange
    mappings = MAP
    # Act
    mapped = map_posix_path(path, mappings)
    # Assert
    assert mapped == expected


def test_tilde_is_read_against_the_home_directory():
    # Arrange
    mappings = MAP
    # Act
    mapped = map_posix_path("~/proj/a.pdf", mappings, home="/home/x")
    # Assert
    assert mapped == r"U:\home\x\proj\a.pdf"


@pytest.mark.parametrize(
    "path",
    [
        "/etc/passwd",
        "/home/xy/a.pdf",
        "/home/x/../y/a.pdf",
        "//home/x/a.pdf",
        "home/x/a.pdf",
        "",
        "/home/x/a\x00b",
    ],
)
def test_an_uncovered_path_maps_to_nothing(path):
    # Arrange
    mappings = MAP
    # Act
    mapped = map_posix_path(path, mappings)
    # Assert
    assert mapped is None


def test_tilde_outside_the_map_maps_to_nothing():
    # Arrange
    mappings = MAP
    # Act
    mapped = map_posix_path("~/a.pdf", mappings, home="/root")
    # Assert
    assert mapped is None


# --- the knob ------------------------------------------------------------------------


def test_without_a_knob_there_is_no_mapping():
    # Arrange
    # Act
    pairs = local_path_map()
    # Assert
    assert pairs == []


def test_the_shared_knob_file_is_read_longest_prefix_first(knob):
    # Arrange
    # Act
    pairs = local_path_map(host="this-host")
    # Assert
    assert pairs == [("/home/x/proj/big", "D:\\big"), ("/home/x", "U:\\home\\x")]


def test_an_entry_for_other_hosts_is_left_out(knob):
    # Arrange
    # Act
    sources = [source for source, _ in local_path_map(host="this-host")]
    # Assert
    assert "/srv/only-there" not in sources


def test_an_entry_applies_on_a_host_its_glob_names(knob):
    # Arrange
    # Act
    sources = [source for source, _ in local_path_map(host="other-host-02")]
    # Assert
    assert "/srv/only-there" in sources


def test_host_config_overrides_the_shared_knob_file(knob):
    # Arrange
    knob.with_name("config.yaml").write_text(
        "notification:\n  html:\n    path_map:\n      - {from: /data, to: 'E:\\data'}\n"
    )
    # Act
    pairs = local_path_map(host="this-host")
    # Assert
    assert pairs == [("/data", "E:\\data")]


BAD_ENTRIES = {
    "relative-from": "{from: home/x, to: 'U:\\x'}",
    "posix-to": "{from: /home/x, to: /mnt/u}",
    "url-to": "{from: /home/x, to: 'https://example.org/'}",
    "missing-to": "{from: /home/x}",
    "unknown-key": "{from: /home/x, to: 'U:\\x', scheme: file}",
    "not-a-mapping": "just-text",
}


@pytest.mark.parametrize("entry", BAD_ENTRIES.values(), ids=BAD_ENTRIES.keys())
def test_an_unusable_entry_is_an_error_when_strict(knob, entry):
    # Arrange
    knob.write_text(f"notification:\n  html:\n    path_map:\n      - {entry}\n")
    # Act
    call = local_path_map
    # Assert
    with pytest.raises(ValueError):
        call()


@pytest.mark.parametrize("entry", BAD_ENTRIES.values(), ids=BAD_ENTRIES.keys())
def test_rendering_skips_an_unusable_entry(knob, entry):
    # Arrange
    knob.write_text(f"notification:\n  html:\n    path_map:\n      - {entry}\n")
    # Act
    page = _linkify("see /home/x/a.pdf")
    # Assert
    assert "<a" not in page


# --- the linkifier with a path map -------------------------------------------------


def test_a_mapped_posix_path_links_to_the_windows_path(knob, parse_html):
    # Arrange
    text = "report: /home/x/proj/a.pdf"
    # Act
    links = _links(_linkify(text), parse_html)
    # Assert
    assert links == [("scitex-open:///U:/home/x/proj/a.pdf", "/home/x/proj/a.pdf")]


def test_the_longest_prefix_wins(knob, parse_html):
    # Arrange
    text = "/home/x/proj/big/run1/"
    # Act
    links = _links(_linkify(text), parse_html)
    # Assert
    assert links == [("scitex-open:///D:/big/run1/", "/home/x/proj/big/run1/")]


def test_a_japanese_path_is_sent_in_the_b64_form(knob, parse_html):
    # Arrange
    text = "/home/x/proj/報告書/見積.pdf"
    # Act
    links = _links(_linkify(text), parse_html)
    # Assert
    assert links == [(_b64("U:/home/x/proj/報告書/見積.pdf"), text)]


def test_the_file_scheme_percent_encodes_japanese_in_the_href_only(
    knob, parse_html, link_scheme
):
    # Arrange
    link_scheme("file")
    text = "/home/x/報告.pdf"
    # Act
    links = _links(_linkify(text), parse_html)
    # Assert
    assert links == [("file:///U:/home/x/%E5%A0%B1%E5%91%8A.pdf", text)]


def test_a_path_with_spaces_and_parentheses_in_angle_brackets(knob, parse_html):
    # Arrange
    text = "<~/proj/budget 2026 (final).xlsx>"
    home = "/home/x"
    import os

    saved = os.environ.get("HOME")
    os.environ["HOME"] = home
    # Act
    try:
        links = _links(_linkify(text), parse_html)
    finally:
        if saved is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = saved
    # Assert
    assert links == [
        (
            _b64("U:/home/x/proj/budget 2026 (final).xlsx"),
            "~/proj/budget 2026 (final).xlsx",
        )
    ]


@pytest.mark.parametrize(
    "text, shown",
    [
        ("保存先は /home/x/proj/mail/。", "/home/x/proj/mail/"),
        ("（/home/x/proj/a.pdf）を参照", "/home/x/proj/a.pdf"),
        ("「/home/x/proj/a.pdf」", "/home/x/proj/a.pdf"),
        ("(see /home/x/proj/a.pdf).", "/home/x/proj/a.pdf"),
        ("/home/x/proj/a(1).pdf, then", "/home/x/proj/a(1).pdf"),
        ("--out=/home/x/proj/out/", "/home/x/proj/out/"),
    ],
)
def test_trailing_punctuation_stays_outside_the_link(knob, parse_html, text, shown):
    # Arrange
    written = text
    # Act
    links = _links(_linkify(written), parse_html)
    # Assert
    assert [label for _href, label in links] == [shown]


def test_the_visible_text_is_exactly_what_was_written(knob, parse_html):
    # Arrange
    text = "保存先は /home/x/proj/mail/。次へ"
    # Act
    page = _linkify(text)
    # Assert
    assert parse_html(page).text() == text


@pytest.mark.parametrize(
    "text",
    [
        "/etc/passwd",
        "/ship it",
        "A/B and and/or",
        "ratio 3/4",
        "x=/home/xy/a.pdf",
        "</b>",
        "./home/x/a.pdf",
        "proj/home/x/a.pdf",
        "~x/a.pdf",
    ],
)
def test_an_unmapped_or_relative_path_stays_text(knob, text):
    # Arrange
    written = text
    # Act
    page = _linkify(written)
    # Assert
    assert "<a" not in page


def test_a_url_path_is_not_taken_for_a_posix_path(knob, parse_html):
    # Arrange
    text = "https://example.org/home/x/a.pdf"
    # Act
    links = _links(_linkify(text), parse_html)
    # Assert
    assert links == [(text, text)]


def test_a_windows_path_is_still_linked_as_written(knob, parse_html):
    # Arrange
    text = r"U:\home\x\proj\mail\ "
    # Act
    links = _links(_linkify(text), parse_html)
    # Assert
    assert links == [
        ("scitex-open:///U:/home/x/proj/mail/", "U:\\home\\x\\proj\\mail\\")
    ]


# --- http(s) URLs: where they end, and what is never linked -----------------------


@pytest.mark.parametrize(
    "text, href",
    [
        ("see https://example.org/pull/78.", "https://example.org/pull/78"),
        ("（https://example.org/a）", "https://example.org/a"),
        ("https://example.org/a。次", "https://example.org/a"),
        ("(https://example.org/a_(b))", "https://example.org/a_(b)"),
        ("https://example.org/a?b=1|2&c=*", "https://example.org/a?b=1|2&c=*"),
    ],
)
def test_a_web_url_ends_before_sentence_punctuation(parse_html, text, href):
    # Arrange
    written = text
    # Act
    links = _links(_linkify(written), parse_html)
    # Assert
    assert [target for target, _label in links] == [href]


@pytest.mark.parametrize(
    "text",
    [
        "https://user:hunter2@example.org/a",
        "http://deploy:tok123@host.example/x?y=1",
    ],
)
def test_a_url_with_a_password_is_never_a_link(text):
    # Arrange
    written = text
    # Act
    page = _linkify(written)
    # Assert
    assert "<a" not in page


@pytest.mark.parametrize(
    "text",
    [
        "https://example.org/dl?token=abc123",
        "https://example.org/dl?file=a.pdf&access_token=abc123",
        "https://example.org/dl?apikey=abc123",
        "https://bucket.example/a.pdf?X-Amz-Signature=0f0f&X-Amz-Expires=60",
        "https://example.org/cb#id_token=abc123",
        "https://example.org/login?user=a&PASSWORD=b",
    ],
)
def test_a_url_with_a_credential_parameter_is_never_a_link(text):
    # Arrange
    written = text
    # Act
    page = _linkify(written)
    # Assert
    assert "<a" not in page


@pytest.mark.parametrize(
    "text",
    [
        "https://example.org/pulls?author=x&page=2",
        "https://example.org/search?keyword=design&sort=signal",
        "https://example.org/a?tokenizer=bpe",
    ],
)
def test_an_ordinary_query_is_still_linked(parse_html, text):
    # Arrange
    written = text
    # Act
    links = _links(_linkify(written), parse_html)
    # Assert
    assert [target for target, _label in links] == [text]


# EOF
