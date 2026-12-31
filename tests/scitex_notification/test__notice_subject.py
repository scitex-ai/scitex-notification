"""Notice subject forms: rendered ``[SciTeX-<agent>]``, old ``[SciTeX][<agent>]`` accepted."""

import pytest

from scitex_notification import (
    MessageFormatError,
    render_template,
    reply_subject,
    validate_message,
)
from scitex_notification._notice import subject_agent
from scitex_notification._templates import NOTICE_RULE


def _body(agent):
    return f"■ DONE\n  - b\n\n{NOTICE_RULE}\nagent: {agent} | host: h | card/PR: -\n"


def _violations(subject, agent=None, reply=False, body_agent=None):
    try:
        validate_message(
            "notice",
            subject,
            _body(body_agent or agent or "a"),
            agent=agent,
            reply=reply,
        )
    except MessageFormatError as exc:
        return "\n".join(exc.violations)
    return ""


def test_render_uses_the_dash_form_for_a_hyphenated_agent():
    # Arrange
    data = {
        "kind": "DONE",
        "title": "x",
        "done": ["b"],
        "meta": {"agent": "cc-affairs", "host": "h"},
    }
    # Act
    subject, _body_text = render_template("notice", data)
    # Assert
    assert subject == "[SciTeX-cc-affairs] DONE: x"


@pytest.mark.parametrize(
    "subject", ["[SciTeX-a] DONE: x", "[SciTeX][a] DONE: x"], ids=["new", "old"]
)
def test_validation_accepts_both_subject_forms(subject):
    # Arrange
    agent = "a"
    # Act
    violations = _violations(subject, agent=agent)
    # Assert
    assert violations == ""


@pytest.mark.parametrize(
    "subject",
    [
        "[SciTeX] DONE: x",
        "[SciTeX-] DONE: x",
        "[SciTeX][a]DONE: x",
        "[SciTeX-a][a] DONE: x",
    ],
)
def test_validation_rejects_malformed_tags(subject):
    # Arrange
    agent = "a"
    # Act
    violations = _violations(subject, agent=agent)
    # Assert
    assert "subject must be '[SciTeX-<agent>]" in violations


@pytest.mark.parametrize(
    "subject", ["Re: [SciTeX-a] DONE: x", "Re: [SciTeX][a] DONE: x"], ids=["new", "old"]
)
def test_reply_validation_accepts_both_subject_forms(subject):
    # Arrange
    agent = "a"
    # Act
    violations = _violations(subject, agent=agent, reply=True)
    # Assert
    assert violations == ""


@pytest.mark.parametrize(
    "original", ["[SciTeX-a] DONE: x", "[SciTeX][a] DONE: x"], ids=["new", "old"]
)
def test_reply_subject_keeps_the_original_form(original):
    # Arrange
    subject = "RE: 返信: " + original
    # Act
    result = reply_subject(subject)
    # Assert
    assert result == "Re: " + original


@pytest.mark.parametrize(
    "subject, agent",
    [
        ("[SciTeX-cc-affairs] DONE: x", "cc-affairs"),
        ("[SciTeX][cc-affairs] DONE: x", "cc-affairs"),
        ("Re: [SciTeX-affairs-30] DONE: x", "affairs-30"),
        ("Re: [SciTeX][affairs-30] DONE: x", "affairs-30"),
    ],
)
def test_agent_check_passes_for_the_named_agent(subject, agent):
    # Arrange
    reply = subject.startswith("Re: ")
    # Act
    violations = _violations(subject, agent=agent, reply=reply)
    # Assert
    assert violations == ""


@pytest.mark.parametrize(
    "subject", ["[SciTeX-cc-affairs] DONE: x", "[SciTeX][cc-affairs] DONE: x"]
)
def test_agent_check_rejects_another_agent(subject):
    # Arrange
    agent = "cc"
    # Act
    violations = _violations(subject, agent=agent, body_agent="cc-affairs")
    # Assert
    assert "subject names agent 'cc-affairs', expected 'cc'" in violations


@pytest.mark.parametrize(
    "subject, expected",
    [
        ("[SciTeX-cc-affairs] DONE: x", "cc-affairs"),
        ("Re: [SciTeX][office] FYI: y", "office"),
        ("返信: [SciTeX-affairs-30] DONE: z", "affairs-30"),
        ("no tag here", None),
    ],
)
def test_subject_agent_reads_either_form(subject, expected):
    # Arrange
    # Act
    agent = subject_agent(subject)
    # Assert
    assert agent == expected
