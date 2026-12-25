"""Every line the writer wrote is shown, above, between and below quoted lines."""

from __future__ import annotations

import email
import email.policy

import pytest

from scitex_notification._inbound import InboxConfig, extract_reply_body, strip_quoted

AGENT = "agent@example.org"
JA_HEAD = "2026年12月25日(金) 14:00 SciTeX Agent <x@example.com> のメール:"
EN_HEAD = "On Fri, 25 Dec 2026 at 14:00, SciTeX Agent <x@example.com> wrote:"
OLD = "> 1. merge it?\n> 2. release it?\n"
FIELDS = "From: Agent\nSent: Friday\nTo: op\nSubject: x\n"

ANSWERS = {
    "between": (
        "> 1. merge it?\n1a\n> 2. release it?\nPlease wait for Monday.\n> bye\n",
        "> 1. merge it?\n1a\n> 2. release it?\nPlease wait for Monday.",
    ),
    "above-between-below": (
        f"Thanks.\n\n{EN_HEAD}\n> 1. merge it?\n\n1a\n\n> 2. release it?\n\n2b\n",
        "Thanks.\n> 1. merge it?\n1a\n> 2. release it?\n2b",
    ),
    "japanese-head": (
        f"{JA_HEAD}\n> 1. merge it?\n1a\n> 2. release it?\n2b\n",
        "> 1. merge it?\n1a\n> 2. release it?\n2b",
    ),
    "japanese-head-on-two-lines": (
        "2026年12月25日(金) 14:00 SciTeX Agent\n<x@example.com> のメール:\n> q\n1a\n",
        "> q\n1a",
    ),
    "english-head-on-three-lines": (
        "Yes\nOn Fri, 25 Dec 2026\nSciTeX Agent <x@example.com>\nwrote:\n> q\n1a\n",
        "Yes\n> q\n1a",
    ),
    "answer-before-the-first-quoted-line": (
        f"{EN_HEAD}\n1a\n> 2. release it?\n2b\n",
        "1a\n> 2. release it?\n2b",
    ),
    "several-answers-in-a-row": (
        "> 1. merge it?\n1a\nand tag it\n\nthen rest\n> 2.\n",
        "> 1. merge it?\n1a\nand tag it\n\nthen rest",
    ),
    "deeper-quotes": (
        "> new\n>> older\n1a\n> > oldest \n> back\n2b\n",
        "> older\n1a\n> back\n2b",
    ),
    "directly-below-a-bullet": (
        "> - first point\n> - second point\n了解です\n>\n> - third\n",
        "> - second point\n了解です",
    ),
    "empty-quoted-line-before-the-answer": ("> q\n>\n> \n1a\n", "> q\n1a"),
    "flowed-quote-is-one-line": (
        "> shall we merge \n> the branch today?\n1a\n",
        "> shall we merge the branch today?\n1a",
    ),
    "his-own-flowed-lines": ("> q\nI think \nso too.\n", "> q\nI think\nso too."),
    "history-at-the-end": (f"1a\n\n{EN_HEAD}\n{OLD}", "1a"),
    "nothing-of-his": (f"{EN_HEAD}\n{OLD}", ""),
    "signature-then-answers": (
        f"1a\n-- \nYusuke\n\n{EN_HEAD}\n> 2. release it?\n2b\n",
        "1a\n> 2. release it?\n2b",
    ),
    "picture-mark-of-a-split-mail": (
        "1a\n> q\n[picture]\n2b",
        "1a\n> q\n[picture]\n2b",
    ),
    "outlook-head-above-marked-lines": (
        f"{FIELDS}\n> 1. merge it?\n1a\n",
        "> 1. merge it?\n1a",
    ),
    "quoted-forward-is-not-repeated": (
        "> Begin forwarded message:\n> Password: invented\nThanks\n",
        "Thanks",
    ),
}


@pytest.mark.parametrize("case", ANSWERS)
def test_every_answer_is_shown_below_the_line_it_answers(case):
    # Arrange
    text, expected = ANSWERS[case]
    # Act
    body = strip_quoted(text, AGENT)
    # Assert
    assert body == expected


@pytest.mark.parametrize(
    ("length", "expected"),
    [(100, "問" * 100), (101, "問" * 99 + "…"), (500, "問" * 99 + "…")],
)
def test_the_quoted_line_is_shortened_to_100_characters(length, expected):
    # Arrange
    text = "> " + "問" * length + "\n1a"
    # Act
    body = strip_quoted(text)
    # Assert
    assert body == f"> {expected}\n1a"


@pytest.mark.parametrize(
    "text",
    [
        "On it.\nOn Monday I go on.",
        "2026年12月25日の予定:\n朝は会議です",
        "See what he wrote\nand decide",
        "これは私のメッセージ\nです",
        "He wrote:\nnever mind",
        "a\n__________\nb",
        "a\n--\nb",
        "From: Tokyo\nTo: Osaka\nby train",
    ],
)
def test_a_line_of_his_that_resembles_a_head_is_kept(text):
    # Arrange
    mailbox = AGENT
    # Act
    body = strip_quoted(text, mailbox)
    # Assert
    assert body == text


@pytest.mark.parametrize("line", ["On it.", "Reply to bob@example.com:"])
def test_a_line_directly_above_the_quote_is_kept(line):
    # Arrange
    text = f"{line}\n{OLD}"
    # Act
    body = strip_quoted(text)
    # Assert
    assert body == line


# --- old text without ">" --------------------------------------------------------

UNMARKED = {
    "english": f"{EN_HEAD}\n\nold one\n\nold two\n",
    "japanese": f"{JA_HEAD}\nold one\nold two\n",
    "mailbox": f"{AGENT} :\nold one\nold two\n",
    "outlook": f"{FIELDS}\nold one\nold two\n",
    "outlook-rule": f"{'_' * 32}\n{FIELDS}\nold one\nold two\n",
    "outlook-japanese": (
        "差出人: Agent\n送信日時: 金曜日\n宛先: op\n件名: x\n\nold\nold\n"
    ),
    "original-message": f"-----Original Message-----\n{FIELDS}\nold one\nold two\n",
    "forwarded": f"---------- Forwarded message ---------\n{FIELDS}\nold\nold\n",
    "apple-forward": f"Begin forwarded message:\n\n{FIELDS}\n> old\n> old\n",
}


@pytest.mark.parametrize("case", UNMARKED)
def test_old_text_without_marks_is_dropped_and_counted(case):
    # Arrange
    text = "1a\n\n" + UNMARKED[case]
    # Act
    body = strip_quoted(text, AGENT)
    # Assert
    assert body == "1a\n[text below the quoted head was not shown (2 lines)]"


def test_the_notice_survives_a_configured_limit():
    # Arrange
    text = "x" * 50 + "\n" + UNMARKED["outlook"]
    # Act
    body = strip_quoted(text, max_body_chars=10)
    # Assert
    assert body.endswith("was not shown (2 lines)]")


# --- through a whole message --------------------------------------------------------

CITE = '<blockquote type="cite">'
HTML_ANSWERS = {
    "between": (
        f"<div>{EN_HEAD.replace('<', '&lt;')}<br></div>{CITE}<p>1. merge it?</p>"
        f"</blockquote><p>1a</p>{CITE}<div>2. release<br>it?</div></blockquote>2b",
        "> 1. merge it?\n1a\n> it?\n2b",
    ),
    "nested": (
        f"{CITE}new{CITE}older</blockquote></blockquote><div>1a</div>",
        "> older\n1a",
    ),
    "history-at-the-end": (f"<p>1a</p>{CITE}<p>old</p><p>old</p></blockquote>", "1a"),
    "gmail-indent-is-his-text": (
        '<b>1a</b><blockquote style="margin:0 0 0 40px;border:none;padding:0px">'
        "and more</blockquote>",
        "1a\nand more",
    ),
    "stray-end-tag": ("</blockquote><p>1a</p>", "1a"),
    "open-ampersand-at-the-end": ("<p>1a</p>Q&A", "1aQ&A"),
}


def _message(content_type: str, body: str):
    raw = (
        "From: op@example.org\r\nMIME-Version: 1.0\r\n"
        f"Content-Type: {content_type}; charset=utf-8\r\n\r\n{body}"
    )
    return email.message_from_bytes(raw.encode(), policy=email.policy.default)


@pytest.mark.parametrize("case", HTML_ANSWERS)
def test_answers_in_an_html_only_mail_are_shown(case):
    # Arrange
    html, expected = HTML_ANSWERS[case]
    # Act
    body = extract_reply_body(_message("text/html", html), AGENT, config=InboxConfig())
    # Assert
    assert body == expected


def test_answers_in_a_flowed_mail_are_shown():
    # Arrange
    message = _message(
        "text/plain; format=flowed", "> shall we merge \r\n> it today?\r\n1a\r\n"
    )
    # Act
    body = extract_reply_body(message, AGENT, config=InboxConfig())
    # Assert
    assert body == "> shall we merge it today?\n1a"
