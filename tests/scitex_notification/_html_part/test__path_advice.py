"""A relative path in a notice is advised against, never rejected."""

from __future__ import annotations

import warnings

import pytest

from scitex_notification import (
    NoticeWarning,
    notice_warnings,
    render_template,
    validate_message,
)

META = {"agent": "worker-1", "host": "compute-01", "refs": ["card-7"]}


def _notice(*done):
    data = {"kind": "DONE", "title": "filed", "meta": META, "done": list(done)}
    return render_template("notice", data)


@pytest.mark.parametrize(
    "line, path",
    [
        (r"- 03_programs\官公需\見積.pdf", r"03_programs\官公需\見積.pdf"),
        ("- company/10_operations/mail/", "company/10_operations/mail/"),
        ("- see ./out/run1/a.csv.", "./out/run1/a.csv"),
        ("- (../docs/spec/a.md)", "../docs/spec/a.md"),
        ("- `src/pkg/module.py`", "src/pkg/module.py"),
        ("- --out=results/2026/a.csv", "results/2026/a.csv"),
    ],
)
def test_a_relative_path_with_two_separators_is_advised_against(line, path):
    # Arrange
    body = f"DONE\n{line}\n"
    # Act
    advice = notice_warnings(body)
    # Assert
    assert advice == [
        f"line 2: {path!r} looks like a relative path; "
        "write the full path so it becomes a link"
    ]


@pytest.mark.parametrize(
    "line",
    [
        r"- U:\home\x\work\a.pdf",
        r"- 保存先U:\home\x\work\a.pdf",
        "- /home/x/work/a.pdf",
        "- ~/proj/docs/a.pdf",
        r"- \\nas01\share\dir\a.pdf",
        "- https://example.org/a/b/c",
        "- file:///C:/a/b/c.pdf",
        r"- <C:\My Files\sub dir\x\y.pdf>",
        "- `pytest tests/unit/test_a.py -q`",
        "- 2026/12/06 and 3/4/5",
        "- docs/a.md",
        "- and/or",
        "- plain words only",
    ],
)
def test_other_text_gets_no_advice(line):
    # Arrange
    body = f"DONE\n{line}\n"
    # Act
    advice = notice_warnings(body)
    # Assert
    assert advice == []


def test_the_validator_warns_and_still_accepts_the_notice():
    # Arrange
    subject, body = _notice(r"filed under 03_programs\office\a.pdf")
    # Act
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = validate_message("notice", subject, body)
    # Assert
    assert (
        result,
        [str(w.message) for w in caught if w.category is NoticeWarning],
    ) == (
        None,
        [
            r"line 2: '03_programs\\office\\a.pdf' looks like a relative path; "
            "write the full path so it becomes a link"
        ],
    )


def test_the_validator_is_silent_for_full_paths():
    # Arrange
    subject, body = _notice(r"filed under U:\home\x\work\03_programs\office\a.pdf")
    # Act
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        validate_message("notice", subject, body)
    # Assert
    assert [w for w in caught if w.category is NoticeWarning] == []


# EOF
