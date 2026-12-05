"""Tests for backtick spans in the HTML part (``_inline`` and ``_sub_item``)."""

import pytest

from scitex_notification._html_part._inline_code import (
    CODE_NOWRAP_MAX_CHARS,
    _inline,
    _sub_item,
)

COMMAND = "scitex-notification --help"
LONG = "uv pip install --python ~/.local/share/venv/bin/python 'pkg[extra]>=1.2.3'"


def test_backtick_span_becomes_a_code_element_without_the_backticks(parse_html):
    # Arrange
    text = f"run `{COMMAND}` on the host"
    # Act
    root = parse_html(_inline(text))
    # Assert
    assert [c.text() for c in root.find_all("code")] == [COMMAND]


def test_text_around_a_code_span_is_kept(parse_html):
    # Arrange
    text = f"run `{COMMAND}` on the host"
    # Act
    root = parse_html(_inline(text))
    # Assert
    assert root.text() == f"run {COMMAND} on the host"


def test_two_spans_on_one_line_become_two_code_elements(parse_html):
    # Arrange
    text = "first `a b` then `c d`."
    # Act
    root = parse_html(_inline(text))
    # Assert
    assert [c.text() for c in root.find_all("code")] == ["a b", "c d"]


def test_code_is_monospace_with_a_background(parse_html):
    # Arrange
    text = f"`{COMMAND}`"
    # Act
    style = parse_html(_inline(text)).find_all("code")[0].attrs["style"]
    # Assert
    assert "monospace" in style and "background:" in style


def test_short_code_does_not_wrap(parse_html):
    # Arrange
    text = "`" + "x" * CODE_NOWRAP_MAX_CHARS + "`"
    # Act
    style = parse_html(_inline(text)).find_all("code")[0].attrs["style"]
    # Assert
    assert "white-space: nowrap" in style


def test_long_code_may_wrap(parse_html):
    # Arrange
    text = f"`{LONG}`"
    # Act
    style = parse_html(_inline(text)).find_all("code")[0].attrs["style"]
    # Assert
    assert "nowrap" not in style and "overflow-wrap: anywhere" in style


@pytest.mark.parametrize("text", ["a lone ` backtick", "empty `` pair", "it's 5` long"])
def test_unpaired_or_empty_backticks_stay_text(parse_html, text):
    # Arrange
    written = text
    # Act
    root = parse_html(_inline(written))
    # Assert
    assert (root.find_all("code"), root.text()) == ([], text)


@pytest.mark.parametrize(
    "text",
    [
        "`<script>alert(1)</script>`",
        '`"><img src=x onerror=alert(1)>`',
        "`a` <b>bold</b> `</code><script>x</script>`",
        '`x" style="background:url(javascript:alert(1))`',
        "`&lt;` & `'`",
    ],
)
def test_markup_in_or_around_code_is_escaped(parse_html, text):
    # Arrange
    allowed = {"code"}
    # Act
    root = parse_html(_inline(text))
    # Assert
    tags = {
        node.tag
        for tag in ("script", "img", "b", "code")
        for node in root.find_all(tag)
    }
    assert tags <= allowed and root.text() == text.replace("`", "")


def test_code_element_has_only_the_style_attribute(parse_html):
    # Arrange
    text = '`x" onclick="alert(1)`'
    # Act
    code = parse_html(_inline(text)).find_all("code")[0]
    # Assert
    assert list(code.attrs) == ["style"]


def test_url_inside_code_is_still_a_link(parse_html):
    # Arrange
    text = "`curl https://example.org/a`"
    # Act
    code = parse_html(_inline(text)).find_all("code")[0]
    # Assert
    assert [a.attrs["href"] for a in code.find_all("a")] == ["https://example.org/a"]


def test_sub_item_that_is_one_code_span_becomes_a_pre_block(parse_html):
    # Arrange
    text = f"`{LONG}`"
    # Act
    root = parse_html(_sub_item(text))
    # Assert
    assert (root.child_tags(), root.text()) == (["pre"], LONG)


def test_pre_block_wraps_long_commands(parse_html):
    # Arrange
    text = f"`{LONG}`"
    # Act
    style = parse_html(_sub_item(text)).find_all("pre")[0].attrs["style"]
    # Assert
    assert "white-space: pre-wrap" in style and "monospace" in style


def test_sub_item_with_text_and_code_stays_inline(parse_html):
    # Arrange
    text = f"then run `{COMMAND}`"
    # Act
    root = parse_html(_sub_item(text))
    # Assert
    assert root.child_tags() == ["code"]


def test_pre_block_escapes_markup(parse_html):
    # Arrange
    text = "`</pre><script>alert(1)</script>`"
    # Act
    root = parse_html(_sub_item(text))
    # Assert
    assert (root.find_all("script"), root.text()) == ([], text.strip("`"))


# EOF
