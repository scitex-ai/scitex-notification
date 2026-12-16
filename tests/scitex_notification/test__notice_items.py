"""Tests for nested DONE/RUNNING items of the ``notice`` template (plain text)."""

import pytest

from scitex_notification import (
    MessageFormatError,
    NoticeWarning,
    notice_warnings,
    render_template,
    validate_message,
)
from scitex_notification._notice_items import NOTICE_SOFT_LINE_WIDTH
from scitex_notification._templates import NOTICE_MAX_LINES, NOTICE_RULE

META = {"agent": "worker-1", "host": "compute-01", "refs": ["card-7"]}
SUBJECT = "[SciTeX][worker-1] DONE: key rotation"
FOOTER = f"\n{NOTICE_RULE}\nagent: worker-1 | host: compute-01 | card/PR: card-7\n"


def _data(**sections):
    return {"kind": "DONE", "title": "key rotation", "meta": META, **sections}


def _section_lines(body, header):
    """The lines of one section of a rendered body, without its header."""
    lines = body.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(header)) + 1
    section = []
    for line in lines[start:]:
        if line.startswith("■") or line.startswith("─"):
            break
        section.append(line)
    while section and not section[-1]:
        section.pop()
    return section


def _render_violations(data):
    with pytest.raises(MessageFormatError) as info:
        render_template("notice", data)
    return "\n".join(info.value.violations)


def _violations(body):
    with pytest.raises(MessageFormatError) as info:
        validate_message("notice", SUBJECT, body, agent="worker-1")
    return "\n".join(info.value.violations)


# --- structured data -> plain text ---------------------------------------------


def test_ordered_sub_items_render_as_numbered_indented_lines():
    # Arrange
    item = {
        "text": "rotate the key:",
        "sub": ["export the old key", "generate a new one", "re-encrypt"],
        "ordered": True,
    }
    # Act
    _, body = render_template("notice", _data(done=[item]))
    # Assert
    assert _section_lines(body, "■ DONE") == [
        "  - rotate the key:",
        "    1. export the old key",
        "    2. generate a new one",
        "    3. re-encrypt",
    ]


def test_unordered_sub_items_render_as_indented_dashes():
    # Arrange
    item = {"text": "checked hosts", "sub": ["compute-01", "compute-02"]}
    # Act
    _, body = render_template("notice", _data(running=[item, "plain item"]))
    # Assert
    assert _section_lines(body, "■ RUNNING") == [
        "  - checked hosts",
        "    - compute-01",
        "    - compute-02",
        "",
        "  - plain item",
    ]


def test_backticks_stay_in_the_plain_text():
    # Arrange
    item = {"text": "run", "sub": ["`scitex-notification --help`"], "ordered": True}
    # Act
    _, body = render_template("notice", _data(done=[item]))
    # Assert
    assert "    1. `scitex-notification --help`" in body.splitlines()


def test_rendered_nested_notice_passes_its_own_validator():
    # Arrange
    items = [{"text": "steps", "sub": ["a", "b"], "ordered": True}, "tail"]
    subject, body = render_template("notice", _data(done=items))
    # Act
    result = validate_message("notice", subject, body, agent="worker-1")
    # Assert
    assert result is None


# --- backward compatibility: a string item starting with two spaces ------------


def test_indented_string_items_become_sub_items_of_the_item_before():
    # Arrange
    done = ["deployed 0.9.3", "  hub restarted", "  - smoke test green", "next item"]
    # Act
    _, body = render_template("notice", _data(done=done))
    # Assert
    assert _section_lines(body, "■ DONE") == [
        "  - deployed 0.9.3",
        "    - hub restarted",
        "    - smoke test green",
        "",
        "  - next item",
    ]


def test_indented_numbered_string_items_become_an_ordered_list():
    # Arrange
    done = ["to install:", "  1) stop the service", "  2) upgrade", "  3) start it"]
    # Act
    _, body = render_template("notice", _data(done=done))
    # Assert
    assert _section_lines(body, "■ DONE") == [
        "  - to install:",
        "    1. stop the service",
        "    2. upgrade",
        "    3. start it",
    ]


def test_indented_string_item_with_nothing_before_it_stays_an_item():
    # Arrange
    done = ["  only line"]
    # Act
    _, body = render_template("notice", _data(done=done))
    # Assert
    assert _section_lines(body, "■ DONE") == ["  - only line"]


def test_flat_string_items_render_exactly_as_before():
    # Arrange
    done = ["first https://example.org/1", "second"]
    # Act
    _, body = render_template("notice", _data(done=done))
    # Assert
    assert _section_lines(body, "■ DONE") == [
        "  - first https://example.org/1",
        "  - second",
    ]


# --- structured data problems ---------------------------------------------------


@pytest.mark.parametrize(
    "item, expected",
    [
        ({"text": "a", "sub": [{"text": "b", "sub": ["c"]}]}, "do not nest further"),
        ({"text": "a", "sub": ["b"], "ordered": "yes"}, "ordered must be true or"),
        ({"text": "a", "children": ["b"]}, "unknown key(s) children"),
        ({"sub": ["b"]}, "done[0].text is empty"),
        ({"text": "a", "sub": ["two\nlines"]}, "done[0].sub[0] must be a single"),
        ({"text": "a", "sub": 3}, "done[0].sub must be a list"),
        ({"text": "a", "items": [{"text": "b"}]}, "items[0] must be a one-line"),
        ({"text": "a", "items": [["b"]]}, "do not nest further"),
        ({"text": "a", "items": ["b"], "sub": ["c"]}, "both sub and items"),
    ],
)
def test_render_reports_a_malformed_item(item, expected):
    # Arrange
    data = _data(done=[item])
    # Act
    violations = _render_violations(data)
    # Assert
    assert expected in violations


# --- hand-written body ------------------------------------------------------------


def test_validator_accepts_hand_written_sub_items():
    # Arrange
    body = (
        "■ DONE\n  - rotate:\n    1. export\n    2. import\n"
        "  - hosts\n    - compute-01\n" + FOOTER
    )
    # Act
    result = validate_message("notice", SUBJECT, body, agent="worker-1")
    # Assert
    assert result is None


@pytest.mark.parametrize(
    "lines, expected",
    [
        ("    - orphan\n", "has no item above it"),
        ("  - a\n    1. x\n    - y\n", "mix '-' and numbered"),
        ("  - a\n    - x\n    1. y\n", "mix '-' and numbered"),
        ("  - a\n    1. x\n    3. y\n", "should be numbered 2"),
        ("  - a\n    2. x\n", "should be numbered 1"),
        ("  - a\n      - too deep\n", "must be one '  - ' line"),
        ("  - a\n   - three spaces\n", "must be one '  - ' line"),
        ("  - a\n\n    - x\n", "no blank line before a sub-item"),
        ("\n  - a\n", "no blank line before a sub-item or first item"),
        ("  - a\n\n\n  - b\n", "only one blank line at a time"),
    ],
)
def test_validator_rejects_malformed_sub_items(lines, expected):
    # Arrange
    body = "■ DONE\n" + lines + FOOTER
    # Act
    violations = _violations(body)
    # Assert
    assert expected in violations


def test_sub_items_count_toward_the_line_limit():
    # Arrange
    sub = [f"step {n}" for n in range(NOTICE_MAX_LINES)]
    data = _data(done=[{"text": "all steps", "sub": sub, "ordered": True}])
    # Act
    violations = _render_violations(data)
    # Assert
    assert f"body has {NOTICE_MAX_LINES + 1} content lines" in violations


def test_item_and_sub_items_at_the_line_limit_pass():
    # Arrange
    sub = [f"step {n}" for n in range(NOTICE_MAX_LINES - 1)]
    data = _data(done=[{"text": "all steps", "sub": sub}])
    # Act
    _, body = render_template("notice", data)
    # Assert
    assert len(_section_lines(body, "■ DONE")) == NOTICE_MAX_LINES


def test_sub_item_line_length_includes_its_indent():
    # Arrange
    body = "■ DONE\n  - a\n    - " + "x" * 195 + "\n" + FOOTER
    # Act
    violations = _violations(body)
    # Assert
    assert "line 3 is 201 characters" in violations


# --- "items" alias and topic spacing -------------------------------------------


def test_items_key_is_another_name_for_sub():
    # Arrange
    item = {"text": "release 14", "items": ["merged", "deployed to dev"]}
    # Act
    _, body = render_template("notice", _data(done=[item]))
    # Assert
    assert _section_lines(body, "■ DONE") == [
        "  - release 14",
        "    - merged",
        "    - deployed to dev",
    ]


def test_topics_with_sub_items_are_separated_by_one_blank_line():
    # Arrange
    done = [
        {"text": "topic A", "items": ["a1"]},
        "topic B",
        {"text": "topic C", "items": ["c1"]},
    ]
    subject, body = render_template("notice", _data(done=done))
    # Act
    result = validate_message("notice", subject, body, agent="worker-1")
    # Assert
    assert (result, _section_lines(body, "■ DONE")) == (
        None,
        ["  - topic A", "    - a1", "", "  - topic B", "", "  - topic C", "    - c1"],
    )


def test_flat_section_has_no_blank_lines_even_next_to_a_nested_one():
    # Arrange
    data = _data(done=["x", "y"], running=[{"text": "r", "items": ["r1"]}, "s"])
    # Act
    _, body = render_template("notice", data)
    # Assert
    assert _section_lines(body, "■ DONE") == ["  - x", "  - y"]


def test_validator_accepts_hand_written_blank_line_between_topics():
    # Arrange
    body = "■ DONE\n  - a\n    - a1\n\n  - b\n    - b1\n" + FOOTER
    # Act
    result = validate_message("notice", SUBJECT, body, agent="worker-1")
    # Assert
    assert result is None


def test_items_alias_counts_toward_the_line_limit():
    # Arrange
    items = [f"point {n}" for n in range(NOTICE_MAX_LINES)]
    data = _data(running=[{"text": "all", "items": items}])
    # Act
    violations = _render_violations(data)
    # Assert
    assert f"body has {NOTICE_MAX_LINES + 1} content lines" in violations


# --- soft advice on long lines ----------------------------------------------------


def test_long_item_line_draws_advice_but_stays_valid():
    # Arrange
    subject, body = render_template("notice", _data(done=["x" * 81, "short"]))
    # Act
    with pytest.warns(NoticeWarning, match="one short headline per topic"):
        result = validate_message("notice", subject, body, agent="worker-1")
    # Assert
    assert result is None


def test_wide_characters_count_two_columns():
    # Arrange: 41 wide characters = 82 columns; 40 = 80 columns
    long_body = "■ DONE\n  - " + "あ" * 41 + "\n" + FOOTER
    short_body = "■ DONE\n  - " + "あ" * 40 + "\n" + FOOTER
    # Act
    advice = (notice_warnings(long_body), notice_warnings(short_body))
    # Assert
    assert (len(advice[0]), advice[1]) == (1, [])


def test_long_sub_item_is_measured_without_its_marker():
    # Arrange
    body = "■ DONE\n  - a\n    1. " + "y" * NOTICE_SOFT_LINE_WIDTH + "\n" + FOOTER
    # Act
    advice = notice_warnings(body)
    # Assert
    assert advice == []


# EOF
