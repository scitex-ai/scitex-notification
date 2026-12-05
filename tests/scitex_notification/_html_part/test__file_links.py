"""Tests for clickable local file/folder links: ``win_path_link`` and the linkifier."""

import re
from pathlib import PureWindowsPath

import pytest

from scitex_notification import (
    MessageFormatError,
    render_message_html,
    render_template,
    validate_message,
    win_path_link,
)
from scitex_notification._html_part import _linkify, local_link_scheme
from scitex_notification._templates import NOTICE_RULE

SUBJECT = "[SciTeX][worker-1] DONE: report ready"
FOOTER = f"\n{NOTICE_RULE}\nagent: worker-1 | host: h | card/PR: -\n"


@pytest.fixture(autouse=True)
def file_scheme(link_scheme):
    """These tests describe the ``file`` form unless one selects another."""
    link_scheme("file")


def _body(item):
    return f"■ DONE\n  - {item}\n{FOOTER}"


def _hrefs(page):
    return re.findall(r'<a href="([^"]*)">', page)


# --- win_path_link -------------------------------------------------------------


@pytest.mark.parametrize(
    "path, expected",
    [
        (r"C:\Users\x\Downloads\dir", "file:///C:/Users/x/Downloads/dir"),
        ("C:\\Users\\x\\Downloads\\dir\\", "file:///C:/Users/x/Downloads/dir/"),
        ("C:/Users/x/Downloads/a.pdf", "file:///C:/Users/x/Downloads/a.pdf"),
        (r"U:\home\x\proj", "file:///U:/home/x/proj"),
        ("c:\\", "file:///c:/"),
        (r"C:\\Users\\x", "file:///C:/Users/x"),
        (r"C:\My Files\a b.pdf", "file:///C:/My%20Files/a%20b.pdf"),
        (
            r"C:\Users\x\Downloads\報告書\予算 2026.xlsx",
            "file:///C:/Users/x/Downloads/%E5%A0%B1%E5%91%8A%E6%9B%B8/"
            "%E4%BA%88%E7%AE%97%202026.xlsx",
        ),
        (
            r"C:\a\50% #1 (final)'s.txt",
            "file:///C:/a/50%25%20%231%20%28final%29%27s.txt",
        ),
        (r"\\nas01\share\dir\a.pdf", "file://nas01/share/dir/a.pdf"),
        (
            "//nas01/share/日本 語/",
            "file://nas01/share/%E6%97%A5%E6%9C%AC%20%E8%AA%9E/",
        ),
    ],
)
def test_win_path_link_returns_the_file_url(path, expected):
    # Arrange
    written = path
    # Act
    url = win_path_link(written)
    # Assert
    assert url == expected


def test_win_path_link_accepts_a_path_object():
    # Arrange
    path = PureWindowsPath(r"C:\Users\x\資料")
    # Act
    url = win_path_link(path)
    # Assert
    assert url == "file:///C:/Users/x/%E8%B3%87%E6%96%99"


@pytest.mark.parametrize(
    "path",
    [
        "",
        "relative\\dir",
        "Downloads/a.pdf",
        "/home/x/a.pdf",
        "~/a.pdf",
        "C:",
        "C:relative.txt",
        "\\\\server",
        "\\\\server\\",
        "javascript:alert(1)",
        "https://example.org/a",
        "file:///C:/a",
        "C:\\a\nb",
    ],
)
def test_win_path_link_refuses_what_is_not_an_absolute_windows_path(path):
    # Arrange
    call = lambda: win_path_link(path)  # noqa: E731
    # Act
    expected = ValueError
    # Assert
    with pytest.raises(expected):
        call()


# --- linkifier: what becomes a link ---------------------------------------------


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            r"saved to C:\Users\x\Downloads\dir\ today",
            '<a href="file:///C:/Users/x/Downloads/dir/">C:\\Users\\x\\Downloads\\dir\\</a>',
        ),
        (
            "see U:/home/x/a.pdf",
            '<a href="file:///U:/home/x/a.pdf">U:/home/x/a.pdf</a>',
        ),
        (
            "open file:///C:/Users/x/Downloads/dir/ now",
            '<a href="file:///C:/Users/x/Downloads/dir/">'
            "file:///C:/Users/x/Downloads/dir/</a>",
        ),
        (
            "open file:///C:/a%20b/資料/",
            '<a href="file:///C:/a%20b/%E8%B3%87%E6%96%99/">file:///C:/a%20b/資料/</a>',
        ),
        (
            r"on \\nas01\share\dir\a.pdf",
            '<a href="file://nas01/share/dir/a.pdf">\\\\nas01\\share\\dir\\a.pdf</a>',
        ),
        (
            r"保存先はC:\Users\x\Downloads\報告書\ です。",
            '<a href="file:///C:/Users/x/Downloads/%E5%A0%B1%E5%91%8A%E6%9B%B8/">'
            "C:\\Users\\x\\Downloads\\報告書\\</a> です。",
        ),
        (
            r"<C:\My Files\a b.pdf>",
            '&lt;<a href="file:///C:/My%20Files/a%20b.pdf">C:\\My Files\\a b.pdf</a>&gt;',
        ),
        (
            r"<\\nas01\share\my dir\>",
            '&lt;<a href="file://nas01/share/my%20dir/">\\\\nas01\\share\\my dir\\</a>&gt;',
        ),
        (
            "<file:///C:/My Files/>",
            '&lt;<a href="file:///C:/My%20Files/">file:///C:/My Files/</a>&gt;',
        ),
        (
            r"<C:\出力（最終）\結果。pdf>",
            '<a href="file:///C:/%E5%87%BA%E5%8A%9B%EF%BC%88%E6%9C%80%E7%B5%82%EF%BC%89/'
            '%E7%B5%90%E6%9E%9C%E3%80%82pdf">',
        ),
        (
            "https://example.org/a?b=1&c=2",
            '<a href="https://example.org/a?b=1&amp;c=2">https://example.org/a?b=1&amp;c=2</a>',
        ),
    ],
)
def test_linkify_links_local_paths_and_urls(text, expected):
    # Arrange
    written = text
    # Act
    page = _linkify(written)
    # Assert
    assert expected in page


# --- linkifier: where a bare path ends ------------------------------------------


@pytest.mark.parametrize(
    "text, shown",
    [
        (r"(see C:\a\dir)", r"C:\a\dir"),
        (r"[C:\a\dir]", r"C:\a\dir"),
        (r"C:\a\report (1).pdf", r"C:\a\report"),
        (r"C:\a\report(1).pdf.", r"C:\a\report(1).pdf"),
        (r"at C:\a\b.pdf, then", r"C:\a\b.pdf"),
        (r"at C:\a\b.pdf: done", r"C:\a\b.pdf"),
        (r"is it C:\a\b.pdf?", r"C:\a\b.pdf"),
        (r"（C:\a\フォルダ）参照", r"C:\a\フォルダ"),
        (r"「C:\a\フォルダ」を開く", r"C:\a\フォルダ"),
        (r"C:\a\フォルダ、次に", r"C:\a\フォルダ"),
        (r"C:\a\フォルダ。", r"C:\a\フォルダ"),
        ("C:\\a\\フォルダ\u3000次", r"C:\a\フォルダ"),
        (r"'C:\a\b.pdf'", r"C:\a\b.pdf"),
        (r'"C:\a\b.pdf"', r"C:\a\b.pdf"),
        (r"**C:\a\b.pdf**", r"C:\a\b.pdf"),
        (r"C:\a\b.pdf | host", r"C:\a\b.pdf"),
        (r"(file:///C:/a/dir/).", "file:///C:/a/dir/"),
    ],
)
def test_linkify_ends_a_bare_path_at_its_delimiter(text, shown):
    # Arrange
    written = text
    # Act
    visible = re.findall(r"<a [^>]*>(.*?)</a>", _linkify(written))
    # Assert
    assert visible == [shown]


def test_linkify_links_two_paths_on_one_line():
    # Arrange
    text = r"from C:\in\a.csv to U:\out\b.csv"
    # Act
    hrefs = _hrefs(_linkify(text))
    # Assert
    assert hrefs == ["file:///C:/in/a.csv", "file:///U:/out/b.csv"]


# --- linkifier: what never becomes a link ---------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "javascript:alert(1)",
        "<javascript:alert(1)>",
        "data:text/html,<b>x</b>",
        "relative\\dir\\a.pdf",
        "./a.pdf and ../b.pdf",
        "/home/x/a.pdf",
        "~/proj/a.pdf",
        "ftp://example.org/a",
        "smb://nas01/share",
        "//nas01/share/dir",
        "ratio 1:/2 and time 12:30",
        "abc:/def",
        "file:relative",
        "file://",
        "<file://>",
        "\\\\server",
    ],
)
def test_linkify_leaves_everything_else_as_text(text):
    # Arrange
    written = text
    # Act
    page = _linkify(written)
    # Assert
    assert "<a" not in page


@pytest.mark.parametrize(
    "text",
    [
        'C:\\a\\"><script>alert(1)</script>',
        '<C:\\a\\" onmouseover="alert(1)>',
        "<C:\\a\\' onmouseover='alert(1)>",
        "C:\\a\\b'onclick='x",
        '<file:///C:/a" onclick="x>',
        "file:///C:/a'onclick='x",
        "<C:\\a&quot;\\b>",
        "<C:\\a\\<b>bold</b>>",
        'https://example.org/"><img src=x onerror=alert(1)>',
        '\\\\nas01\\share\\"><svg onload=alert(1)>',
    ],
)
def test_linkify_keeps_quotes_and_angle_brackets_from_breaking_out(text):
    # Arrange
    allowed = re.compile(r'<a href="[^"<>\']*">|</a>')
    # Act
    leftover = allowed.sub("", _linkify(text))
    # Assert
    assert not re.search(r"[<>\"']", leftover)


@pytest.mark.parametrize(
    "text",
    [
        '<C:\\a\\" onmouseover="alert(1)>',
        '<C:\\My Files\\it\'s "final" & done.pdf>',
        '<file:///C:/a" onclick="x>',
        "file:///C:/a/&<>\"'",
        r"<\\nas01\share\a&b 'c'>",
    ],
)
def test_linkify_builds_file_hrefs_from_safe_characters_only(text):
    # Arrange
    safe = re.compile(r"file://[A-Za-z0-9_.~/:%-]*")
    # Act
    hrefs = _hrefs(_linkify(text))
    # Assert
    assert hrefs and all(safe.fullmatch(href) for href in hrefs)


# --- notices: validation and both parts -----------------------------------------

ITEMS = [
    r"report saved to C:\Users\x\Downloads\報告書\予算.xlsx",
    r"folder U:\home\x\proj\out\ is ready",
    r"open <C:\Users\x\My Files\a b.pdf> to review",
    "listing at file:///C:/Users/x/Downloads/dir/",
    r"shared copy on \\nas01\share\dir\a.pdf",
]


@pytest.mark.parametrize("item", ITEMS)
@pytest.mark.parametrize("reply", [False, True])
def test_notice_validation_accepts_local_path_lines(item, reply):
    # Arrange
    subject = ("Re: " if reply else "") + SUBJECT
    # Act
    result = validate_message(
        "notice", subject, _body(item), agent="worker-1", reply=reply
    )
    # Assert
    assert result is None


def test_notice_line_limit_still_applies_to_a_long_path():
    # Arrange
    body = _body("C:\\" + "a" * 200)
    # Act
    call = lambda: validate_message("notice", SUBJECT, body)  # noqa: E731
    # Assert
    with pytest.raises(MessageFormatError, match="at most 200"):
        call()


def test_rendered_notice_keeps_the_path_as_written_in_plain_text():
    # Arrange
    data = {
        "kind": "DONE",
        "title": "report ready",
        "done": [ITEMS[2]],
        "meta": {"agent": "worker-1", "host": "h"},
    }
    # Act
    _, body = render_template("notice", data)
    # Assert
    assert f"  - {ITEMS[2]}\n" in body


def test_html_alternative_links_a_windows_folder():
    # Arrange
    body = _body(ITEMS[0])
    # Act
    page = render_message_html("notice", SUBJECT, body)
    # Assert
    assert (
        '<a href="file:///C:/Users/x/Downloads/%E5%A0%B1%E5%91%8A%E6%9B%B8/'
        '%E4%BA%88%E7%AE%97.xlsx">C:\\Users\\x\\Downloads\\報告書\\予算.xlsx</a>'
        in page
    )


def test_html_alternative_of_a_reply_links_an_angle_delimited_path():
    # Arrange
    body = _body(ITEMS[2])
    # Act
    page = render_message_html("notice", "Re: " + SUBJECT, body, reply=True)
    # Assert
    assert (
        '&lt;<a href="file:///C:/Users/x/My%20Files/a%20b.pdf">'
        "C:\\Users\\x\\My Files\\a b.pdf</a>&gt;" in page
    )


def test_html_alternative_links_a_path_in_a_question_and_its_option():
    # Arrange
    body = (
        "■ NEEDS YOU\n"
        "1. Publish C:\\out\\報告.pdf?\n"
        "   A) yes, from <C:\\out dir\\>\n"
        "   B) no\n"
        "   -> recommend: A\n"
        '   reply: "1 A"\n' + FOOTER
    )
    # Act
    hrefs = _hrefs(
        render_message_html("notice", "[SciTeX][worker-1] NEEDS-YOU: publish", body)
    )
    # Assert
    assert hrefs == ["file:///C:/out/%E5%A0%B1%E5%91%8A.pdf", "file:///C:/out%20dir/"]


# --- the scitex-open scheme -------------------------------------------------------


@pytest.mark.parametrize(
    "path, expected",
    [
        ("C:\\Users\\x\\Downloads\\dir\\", "scitex-open:///C:/Users/x/Downloads/dir/"),
        ("U:/home/x/a.pdf", "scitex-open:///U:/home/x/a.pdf"),
        (r"C:\My Files\報告.pdf", "scitex-open:///C:/My%20Files/%E5%A0%B1%E5%91%8A.pdf"),
        (r"C:\a\50% #1?.txt", "scitex-open:///C:/a/50%25%20%231%3F.txt"),
    ],
)
def test_win_path_link_builds_a_scitex_open_url(path, expected):
    # Arrange
    written = path
    # Act
    url = win_path_link(written, scheme="scitex-open")
    # Assert
    assert url == expected


@pytest.mark.parametrize(
    "path, scheme",
    [
        (r"\\nas01\share\dir", "scitex-open"),
        (r"C:\a", "smb"),
        (r"C:\a", "javascript"),
    ],
)
def test_win_path_link_refuses_unc_and_unknown_schemes(path, scheme):
    # Arrange
    call = lambda: win_path_link(path, scheme=scheme)  # noqa: E731
    # Act
    expected = ValueError
    # Assert
    with pytest.raises(expected):
        call()


def test_scitex_open_is_the_default_scheme_of_a_drive_path(link_scheme):
    # Arrange
    link_scheme(None)
    # Act
    page = _linkify(r"saved to C:\Users\x\Downloads\dir\ today")
    # Assert
    assert (
        '<a href="scitex-open:///C:/Users/x/Downloads/dir/">'
        "C:\\Users\\x\\Downloads\\dir\\</a>" in page
    )


def test_unc_paths_and_file_urls_stay_file_links_under_scitex_open(link_scheme):
    # Arrange
    link_scheme("scitex-open")
    text = r"on \\nas01\share\a.pdf, file:///C:/a/dir/ and <C:\My Files\>"
    # Act
    hrefs = _hrefs(_linkify(text))
    # Assert
    assert hrefs == [
        "file://nas01/share/a.pdf",
        "file:///C:/a/dir/",
        "scitex-open:///C:/My%20Files/",
    ]


def test_config_file_selects_the_file_scheme(link_scheme, tmp_path):
    # Arrange
    link_scheme(None)
    config = tmp_path / "scitex" / "notification" / "config.yaml"
    config.parent.mkdir(parents=True)
    config.write_text("notification:\n  html:\n    local_link_scheme: file\n")
    # Act
    hrefs = _hrefs(_linkify(r"C:\out\a.pdf"))
    # Assert
    assert hrefs == ["file:///C:/out/a.pdf"]


def test_environment_overrides_the_config_file(link_scheme, tmp_path):
    # Arrange
    config = tmp_path / "scitex" / "notification" / "config.yaml"
    config.parent.mkdir(parents=True)
    config.write_text("notification:\n  html:\n    local_link_scheme: file\n")
    link_scheme("scitex-open")
    # Act
    scheme = local_link_scheme()
    # Assert
    assert scheme == "scitex-open"


def test_unknown_configured_scheme_is_an_error(link_scheme):
    # Arrange
    link_scheme("smb")
    # Act
    call = lambda: _linkify(r"C:\out\a.pdf")  # noqa: E731
    # Assert
    with pytest.raises(ValueError, match="scitex-open, file"):
        call()


@pytest.mark.parametrize(
    "text",
    [
        '<C:\\a\\" onmouseover="alert(1)>',
        "<C:\\My Files\\it's \"final\" & done.pdf>",
        "C:\\a\\b#x&y=1;z",
        "`C:\\a\\b&c;d.pdf`",
    ],
)
def test_scitex_open_hrefs_hold_safe_characters_only(text, link_scheme):
    # Arrange
    link_scheme("scitex-open")
    safe = re.compile(r"scitex-open:///[A-Za-z]:/[A-Za-z0-9_.~/%-]*")
    # Act
    hrefs = _hrefs(_linkify(text))
    # Assert
    assert hrefs and all(safe.fullmatch(href) for href in hrefs)


DONE_NOTICE = {
    "kind": "DONE",
    "title": "report ready",
    "done": [ITEMS[0], "run `make test` first"],
    "meta": {"agent": "worker-1", "host": "h"},
}


def test_plain_text_part_names_no_scheme_and_keeps_backticks(link_scheme):
    # Arrange
    link_scheme(None)
    # Act
    _, body = render_template("notice", DONE_NOTICE)
    # Assert
    assert body.startswith(f"■ DONE\n  - {ITEMS[0]}\n  - run `make test` first\n")


def test_html_alternative_uses_scitex_open_by_default(link_scheme):
    # Arrange
    link_scheme(None)
    subject, body = render_template("notice", DONE_NOTICE)
    # Act
    page = render_message_html("notice", subject, body)
    # Assert
    assert _hrefs(page) == [
        "scitex-open:///C:/Users/x/Downloads/%E5%A0%B1%E5%91%8A%E6%9B%B8/"
        "%E4%BA%88%E7%AE%97.xlsx"
    ]


# --- code spans ------------------------------------------------------------------


def test_backticks_become_a_code_span_without_the_backticks():
    # Arrange
    text = "run `ls -la  /tmp` there"
    # Act
    page = _linkify(text)
    # Assert
    assert re.fullmatch(
        r'run <code style="[^"<>]*monospace[^"<>]*">ls -la  /tmp</code> there',
        page,
    )


@pytest.mark.parametrize(
    "text",
    [
        "`<script>alert(1)</script>`",
        '`" onmouseover="alert(1)`',
        "`</code><img src=x onerror=alert(1)>`",
        "`a && b > c 'd'`",
        '`C:\\a\\"><svg onload=alert(1)>`',
    ],
)
def test_code_span_content_is_escaped(text):
    # Arrange
    allowed = re.compile(r'<code style="[^"<>]*">|</code>|<a href="[^"<>\']*">|</a>')
    # Act
    leftover = allowed.sub("", _linkify(text))
    # Assert
    assert not re.search(r"[<>\"']", leftover)


@pytest.mark.parametrize(
    "text",
    [
        "`curl https://example.org/a`",
        r"`copy C:\in\a.csv U:\out\`",
        r"`C:\tools\run.exe --all`",
        "`cat file:///C:/a.txt`",
    ],
)
def test_code_span_with_a_command_is_not_linked(text):
    # Arrange
    written = text
    # Act
    page = _linkify(written)
    # Assert
    assert "<a" not in page and "<code" in page


@pytest.mark.parametrize(
    "text, href",
    [
        (r"`C:\a\b.pdf`", "file:///C:/a/b.pdf"),
        (r"`U:\home\x\報告書\`", "file:///U:/home/x/%E5%A0%B1%E5%91%8A%E6%9B%B8/"),
        (r"`\\nas01\share\a.pdf`", "file://nas01/share/a.pdf"),
    ],
)
def test_code_span_holding_exactly_one_path_is_linked(text, href):
    # Arrange
    shown = text.strip("`")
    # Act
    page = _linkify(text)
    # Assert
    assert re.fullmatch(
        rf'<a href="{re.escape(href)}"><code style="[^"]*">{re.escape(shown)}</code></a>',
        page,
    )


@pytest.mark.parametrize("text", ["a ` b", "``", "price is 5` and"])
def test_unpaired_backticks_stay_text(text):
    # Arrange
    written = text
    # Act
    page = _linkify(written)
    # Assert
    assert "<code" not in page and "`" in page


def test_html_alternative_renders_the_code_span():
    # Arrange
    subject, body = render_template("notice", DONE_NOTICE)
    # Act
    page = render_message_html("notice", subject, body)
    # Assert
    assert ">make test</code> first</li>" in page
