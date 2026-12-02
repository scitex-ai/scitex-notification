"""Reply threading: Re: subjects, References chains, headers on real messages."""

from __future__ import annotations

import email
import email.policy
import inspect

import pytest

from scitex_notification import (
    MessageFormatError,
    reply_headers,
    reply_subject,
    send_email,
    thread_references,
    validate_message,
)
from scitex_notification._backends._email import _build_message
from scitex_notification._templates import NOTICE_RULE

ROOT = "<root.1@scitex.ai>"
PARENT = "<reply.2@gmail.com>"
SUBJECT = "[SciTeX][worker-1] DONE: nightly progress"
BODY = f"""\
■ DONE
  - step 3 finished https://example.org/run/43

{NOTICE_RULE}
agent: worker-1 | host: compute-01 | card/PR: card-7
"""
NEEDS_YOU_BODY = f"""\
■ NEEDS YOU
1. Merge PR 12?
   A) merge
   B) wait
   -> recommend: A
   reply: "1 A"

{NOTICE_RULE}
agent: worker-1 | host: compute-01 | card/PR: card-7
"""


def _reparse(msg):
    return email.message_from_bytes(msg.as_bytes(), policy=email.policy.default)


@pytest.mark.parametrize(
    "subject",
    [
        SUBJECT,
        f"Re: {SUBJECT}",
        f"RE: Re:  {SUBJECT}",
        f"返信: {SUBJECT}",
        f"Fwd: {SUBJECT}",
    ],
)
def test_reply_subject_has_exactly_one_re(subject):
    # Arrange
    original = subject
    # Act
    result = reply_subject(original)
    # Assert
    assert result == f"Re: {SUBJECT}"


def test_reply_subject_refuses_an_empty_subject():
    # Arrange
    subject = "Re: "
    # Act
    call = lambda: reply_subject(subject)  # noqa: E731
    # Assert
    with pytest.raises(ValueError):
        call()


def test_references_are_parent_chain_then_parent():
    # Arrange
    chain = f"{ROOT}  <mid.3@scitex.ai>"
    # Act
    refs = thread_references(PARENT, chain)
    # Assert
    assert refs == [ROOT, "<mid.3@scitex.ai>", PARENT]


def test_references_drop_duplicates_and_end_with_parent():
    # Arrange
    chain = [ROOT, PARENT, ROOT]
    # Act
    refs = thread_references(PARENT, chain)
    # Assert
    assert refs == [ROOT, PARENT]


def test_long_chains_keep_root_and_newest():
    # Arrange
    chain = [f"<m{i}@x.org>" for i in range(40)]
    # Act
    refs = thread_references(PARENT, chain)
    # Assert
    assert (len(refs), refs[0], refs[-1]) == (20, "<m0@x.org>", PARENT)


@pytest.mark.parametrize("bad", ["no-brackets@x.org", "<a b@x.org>", "<x@y>\r\nBcc: z"])
def test_reply_headers_reject_malformed_ids(bad):
    # Arrange
    parent = bad
    # Act
    call = lambda: reply_headers(parent, None)  # noqa: E731
    # Assert
    with pytest.raises(ValueError):
        call()


def test_reply_headers_without_parent_are_empty():
    # Arrange
    parent = None
    # Act
    headers = reply_headers(parent)
    # Assert
    assert headers == {}


def test_built_reply_carries_in_reply_to_and_references():
    # Arrange
    args = ("ops@example.org", f"Re: {SUBJECT}", "body", "agent@example.org")
    # Act
    msg = _reparse(_build_message(*args, in_reply_to=PARENT, references=[ROOT]))
    # Assert
    assert (msg["In-Reply-To"], msg["References"]) == (PARENT, f"{ROOT} {PARENT}")


def test_built_message_without_parent_has_no_threading_headers():
    # Arrange
    args = ("ops@example.org", SUBJECT, "body", "agent@example.org")
    # Act
    msg = _reparse(_build_message(*args))
    # Assert
    assert (msg["In-Reply-To"], msg["References"]) == (None, None)


def test_public_send_email_takes_reply_keywords():
    # Arrange
    params = inspect.signature(send_email).parameters
    # Act
    kinds = [params[name].kind for name in ("in_reply_to", "references")]
    # Assert
    assert kinds == [inspect.Parameter.KEYWORD_ONLY] * 2


# --- notice reply subjects -------------------------------------------------------


def test_notice_reply_subject_passes_in_reply_mode():
    # Arrange
    subject = f"Re: {SUBJECT}"
    # Act
    result = validate_message("notice", subject, BODY, agent="worker-1", reply=True)
    # Assert
    assert result is None


def test_notice_reply_subject_is_rejected_outside_reply_mode():
    # Arrange
    subject = f"Re: {SUBJECT}"
    # Act
    call = lambda: validate_message("notice", subject, BODY, agent="worker-1")  # noqa: E731
    # Assert
    with pytest.raises(MessageFormatError):
        call()


@pytest.mark.parametrize("subject", [SUBJECT, f"Re: Re: {SUBJECT}", "Re: anything"])
def test_reply_mode_requires_one_re_and_a_notice_subject(subject):
    # Arrange
    reply = subject
    # Act
    call = lambda: validate_message(  # noqa: E731
        "notice", reply, BODY, agent="worker-1", reply=True
    )
    # Assert
    with pytest.raises(MessageFormatError):
        call()


def test_reply_mode_still_checks_the_agent():
    # Arrange
    subject = f"Re: {SUBJECT}".replace("worker-1", "worker-2")
    # Act
    call = lambda: validate_message(  # noqa: E731
        "notice", subject, BODY, agent="worker-1", reply=True
    )
    # Assert
    with pytest.raises(MessageFormatError):
        call()


def test_needs_you_body_may_reply_into_a_done_thread():
    # Arrange: the thread subject's KIND is its first notice's
    subject = f"Re: {SUBJECT}"
    # Act
    result = validate_message(
        "notice", subject, NEEDS_YOU_BODY, agent="worker-1", reply=True
    )
    # Assert
    assert result is None


def test_reply_mode_still_checks_the_body():
    # Arrange
    body = BODY.replace("■ DONE", "DONE")
    # Act
    call = lambda: validate_message(  # noqa: E731
        "notice", f"Re: {SUBJECT}", body, agent="worker-1", reply=True
    )
    # Assert
    with pytest.raises(MessageFormatError):
        call()


# EOF
