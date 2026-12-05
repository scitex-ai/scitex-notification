"""Tests for nested steps and sub-bullets under a DONE/RUNNING notice item."""

import pytest

from scitex_notification import MessageFormatError, render_template, validate_message
from scitex_notification._templates import NOTICE_RULE

SUBJECT = "[SciTeX][worker-1] DONE: handler installed"
FOOTER = f"\n{NOTICE_RULE}\nagent: worker-1 | host: h | card/PR: -\n"
META = {"agent": "worker-1", "host": "h"}


def _data(**sections):
    return {"kind": "DONE", "title": "handler installed", "meta": META, **sections}


def _render_problems(data):
    with pytest.raises(MessageFormatError) as caught:
        render_template("notice", data)
    return " | ".join(caught.value.violations)


def _problems(body):
    with pytest.raises(MessageFormatError) as caught:
        validate_message("notice", SUBJECT, body)
    return " | ".join(caught.value.violations)


def test_steps_render_as_numbered_lines_indented_under_their_item():
    # Arrange
    data = _data(
        done=[
            "handler installed",
            {
                "text": "ご確認の手順（ノートPCで）",
                "steps": ["メールを開く", "リンクを押す"],
            },
        ]
    )
    # Act
    _, body = render_template("notice", data)
    # Assert
    assert (
        "■ DONE\n"
        "  - handler installed\n"
        "  - ご確認の手順（ノートPCで）\n"
        "    1. メールを開く\n"
        "    2. リンクを押す\n"
    ) in body


def test_items_render_as_sub_bullets_under_their_item():
    # Arrange
    data = _data(running={"text": "two jobs", "items": ["build", "upload"]})
    # Act
    _, body = render_template("notice", data)
    # Assert
    assert "  - two jobs\n    - build\n    - upload\n" in body


def test_rendered_nested_notice_passes_validation():
    # Arrange
    data = _data(done=[{"text": "check", "steps": ["one", "two", "three"]}])
    subject, body = render_template("notice", data)
    # Act
    result = validate_message("notice", subject, body, agent="worker-1")
    # Assert
    assert result is None


def test_plain_string_items_render_exactly_as_before():
    # Arrange
    data = _data(done=["first", "second"])
    # Act
    _, body = render_template("notice", data)
    # Assert
    assert body == "■ DONE\n  - first\n  - second\n" + FOOTER


@pytest.mark.parametrize(
    "item, problem",
    [
        ({"text": "a", "steps": ["x"], "items": ["y"]}, "either 'steps' or 'items'"),
        ({"text": "a", "notes": ["x"]}, "either 'steps' or 'items'"),
        ({"steps": ["x"]}, "done[0].text is empty"),
        ({"text": "a", "steps": "x"}, "done[0].steps must be a list"),
        ({"text": "a", "steps": ["x\ny"]}, "done[0].steps[0] must be a single line"),
        ({"text": "a", "steps": [""]}, "done[0].steps[0] is empty"),
        ({"text": "a", "steps": [{"text": "b", "steps": ["c"]}]}, "one nesting level"),
    ],
)
def test_render_refuses_a_malformed_nested_item(item, problem):
    # Arrange
    data = _data(done=[item])
    # Act
    problems = _render_problems(data)
    # Assert
    assert problem in problems


@pytest.mark.parametrize(
    "lines, problem",
    [
        ("    1. orphan step\n  - item\n", "must be one '  - ' line"),
        ("  - item\n    2. starts at two\n", "should be numbered 1"),
        ("  - item\n    1. one\n    3. skips\n", "should be numbered 2"),
        ("  - item\n    1. one\n    - mixed\n", "not both"),
        ("  - item\n      1. six spaces\n", "must be one '  - ' line"),
        ("  - item\n\n    1. after a blank\n", "no blank line between bullets"),
        ("  - item\n    1. " + "x" * 200 + "\n", "at most 200"),
    ],
)
def test_validation_reports_a_malformed_nested_line(lines, problem):
    # Arrange
    body = "■ DONE\n" + lines + FOOTER
    # Act
    problems = _problems(body)
    # Assert
    assert problem in problems


def test_nested_lines_count_toward_the_content_line_limit():
    # Arrange
    steps = "".join(f"    {n}. step\n" for n in range(1, 41))
    body = "■ DONE\n  - item\n" + steps + FOOTER
    # Act
    problems = _problems(body)
    # Assert
    assert "41 content lines; at most 40" in problems
