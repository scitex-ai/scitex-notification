"""Every line the writer wrote is shown, above, between and below quoted lines."""

from __future__ import annotations

import email
import email.policy
import json
from pathlib import Path

import pytest

from scitex_notification._inbound import InboxConfig, extract_reply_body, strip_quoted
from scitex_notification._inbound._quotes import ABOVE, BORDER

AGENT = "agent@example.org"
JA_HEAD = "2026年12月25日(金) 14:00 SciTeX Agent <x@example.com> のメール:"
EN_HEAD = "On Fri, 25 Dec 2026 at 14:00, SciTeX Agent <x@example.com> wrote:"
OLD = "> 1. merge it?\n> 2. release it?\n"
FIELDS = "From: Agent\nSent: Friday\nTo: op\nSubject: x\n"


def _quoted(count: int) -> str:
    """The last line of a body: how many quoted lines the mail had."""
    lines = "1 line" if count == 1 else f"{count} lines"
    return f"[{lines} marked as quoted; only the one above an answer is shown]"


#: (the mail, what is shown of it, how many quoted lines it has)
ANSWERS = {
    "between": (
        "> 1. merge it?\n1a\n> 2. release it?\nPlease wait for Monday.\n> bye\n",
        "> 1. merge it?\n1a\n> 2. release it?\nPlease wait for Monday.",
        3,
    ),
    "above-between-below": (
        f"Thanks.\n\n{EN_HEAD}\n> 1. merge it?\n\n1a\n\n> 2. release it?\n\n2b\n",
        f"Thanks.\n{ABOVE.format(EN_HEAD)}\n> 1. merge it?\n1a\n> 2. release it?\n2b",
        2,
    ),
    "japanese-head": (
        f"{JA_HEAD}\n> 1. merge it?\n1a\n> 2. release it?\n2b\n",
        f"{ABOVE.format(JA_HEAD)}\n> 1. merge it?\n1a\n> 2. release it?\n2b",
        2,
    ),
    "japanese-head-on-two-lines": (
        "2026年12月25日(金) 14:00 SciTeX Agent\n<x@example.com> のメール:\n> q\n1a\n",
        f"{ABOVE.format(JA_HEAD)}\n> q\n1a",
        1,
    ),
    "english-head-on-three-lines": (
        "Yes\nOn Fri, 25 Dec 2026 at 14:00, SciTeX Agent\n<x@example.com>\nwrote:\n> q\n1a\n",
        f"Yes\n{ABOVE.format(EN_HEAD)}\n> q\n1a",
        1,
    ),
    "answer-before-the-first-quoted-line": (
        f"{EN_HEAD}\n1a\n> 2. release it?\n2b\n",
        f"{BORDER}\n{EN_HEAD}\n1a\n> 2. release it?\n2b",
        1,
    ),
    "several-answers-in-a-row": (
        "> 1. merge it?\n1a\nand tag it\n\nthen rest\n> 2.\n",
        "> 1. merge it?\n1a\nand tag it\n\nthen rest",
        2,
    ),
    "deeper-quotes": (
        "> new\n>> older\n1a\n> > oldest \n> back\n2b\n",
        "> older\n1a\n> back\n2b",
        4,
    ),
    "directly-below-a-bullet": (
        "> - first point\n> - second point\n了解です\n>\n> - third\n",
        "> - second point\n了解です",
        3,
    ),
    "empty-quoted-line-before-the-answer": ("> q\n>\n> \n1a\n", "> q\n1a", 1),
    "flowed-quote-is-one-line": (
        "> shall we merge \n> the branch today?\n1a\n",
        "> shall we merge the branch today?\n1a",
        2,
    ),
    "his-own-flowed-lines": ("> q\nI think \nso too.\n", "> q\nI think\nso too.", 1),
    "history-at-the-end": (
        f"1a\n\n{EN_HEAD}\n{OLD}",
        f"1a\n{ABOVE.format(EN_HEAD)}",
        2,
    ),
    "nothing-of-his": (f"{EN_HEAD}\n{OLD}", ABOVE.format(EN_HEAD), 2),
    "signature-then-answers": (
        f"1a\n-- \nYusuke\n\n{EN_HEAD}\n> 2. release it?\n2b\n",
        f"1a\n--\nYusuke\n{ABOVE.format(EN_HEAD)}\n> 2. release it?\n2b",
        1,
    ),
    "picture-mark-of-a-split-mail": (
        "1a\n> q\n[picture]\n2b",
        "1a\n> q\n[picture]\n2b",
        1,
    ),
    "outlook-head-above-marked-lines": (
        f"{FIELDS}\n> 1. merge it?\n1a\n",
        f"{BORDER}\n{FIELDS}> 1. merge it?\n1a",
        1,
    ),
    "quoted-forward-is-not-repeated": (
        "> Begin forwarded message:\n> Password: invented\nThanks\n",
        "Thanks",
        2,
    ),
}


@pytest.mark.parametrize("case", ANSWERS)
def test_every_answer_is_shown_below_the_line_it_answers(case):
    # Arrange
    text, expected, count = ANSWERS[case]
    # Act
    body = strip_quoted(text, AGENT)
    # Assert
    assert body == f"{expected}\n{_quoted(count)}".strip()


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
    assert body == f"> {expected}\n1a\n{_quoted(1)}"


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
    assert body == f"{line}\n{_quoted(2)}"


@pytest.mark.parametrize(
    ("his", "head"),
    [
        ("On Monday I release it.", "Agent <x@example.com> wrote:"),
        ("2026年12月25日に出してください。", "Agent <x@example.com> のメール:"),
        ("Please send it to <bob@example.com>:", ""),
        ("On Monday I plan to publish", "Agent <x@example.com> wrote:"),
        ("On 25 Dec 2026 at 14:00 I publish", "Agent <x@example.com> wrote:"),
        ("2026年12月25日 14:00 に出す", "Agent <x@example.com> のメール:"),
        ("On 25 Dec 2026 at 14:00, we publish", "2b\n<x@example.com> wrote:"),
        ("On 25 Dec 2026 at 14:00, A", "-- \n<x@example.com> wrote:"),
        ("On Monday I saw what he wrote:", ""),
        ("I agree with what Bob <bob@example.com> wrote:", ""),
        (f"Please ask {AGENT}:", ""),
        ("See what he wrote", ""),
        ("これは私のメッセージ", ""),
    ],
)
def test_his_sentence_above_a_quote_is_not_taken_for_its_head(his, head):
    # Arrange
    text = "\n".join(x for x in (his, head, "> old") if x)
    # Act
    body = strip_quoted(text, AGENT)
    # Assert
    assert body.split("\n")[0] == his


@pytest.mark.parametrize(
    "his",
    [
        "On 25 Dec 2026 at 14:00, send <editor@example.com> this exact subject:",
        "On 25 Dec 2026 at 14:00, I will read what he wrote:",
        "2026年12月25日 14:00 <editor@example.com> 宛てに下の件名を使ってください：",
    ],
)
def test_a_sentence_that_looks_like_the_line_of_a_program_is_still_shown(his):
    # Arrange
    text = f"New introduction\n{his}\n> Review notes"
    # Act
    body = strip_quoted(text, AGENT)
    # Assert
    assert body == f"New introduction\n{ABOVE.format(his)}\n{_quoted(1)}"


@pytest.mark.parametrize(
    "head",
    [
        EN_HEAD,
        JA_HEAD,
        "On Fri, Dec 25, 2026 at 2:00 PM SciTeX Agent <\nx@example.com> wrote:",
        "On Fri, 25 Dec 2026 at 14:00, SciTeX Agent\n<x@example.com>\nwrote:",
        "On 12/25/26 14:00, SciTeX Agent wrote:",
        "2026/12/25 14:00、SciTeX Agent <x@example.com>：",
        "2026年12月25日(金) 14:00 SciTeX Agent\n<x@example.com> のメール:",
    ],
)
def test_the_line_of_a_mail_program_above_a_quote_is_shown_in_brackets(head):
    # Arrange
    shown = ABOVE.format(head.replace("\n", " "))
    # Act
    body = strip_quoted(f"1a\n\n{head}\n> old", AGENT)
    # Assert
    assert body == f"1a\n{shown}\n{_quoted(1)}"


# --- old text without ">": shown whole, below a line that names the border ----------

NOTE = "[a forwarded mail was not shown"
FOUR = "差出人: Agent\n件名: x\n日時: 月曜日\n宛先: op\n"
WRAPPED = "Subject: a long subject that\n goes on\nand on\n"

#: (his words above the head, the head and all below it)
UNMARKED = {
    "english": ("1a", f"{EN_HEAD}\n\nold one\n\nold two"),
    "english-on-three-lines": ("1a", f"On Monday Agent\n<{AGENT}>\nwrote:\nold"),
    "japanese": ("1a", f"{JA_HEAD}\nold one\nold two"),
    "mailbox": ("1a", f"{AGENT} :\nold one\nold two"),
    "outlook": ("1a", f"{FIELDS}\nold one\nold two"),
    "outlook-rule": ("1a", f"{'_' * 32}\n{FIELDS}\nold one\nold two"),
    "outlook-japanese": (
        "1a",
        "差出人: Agent\n送信日時: 金曜日\n宛先: op\n件名: x\n\nold\nold",
    ),
    "original-message": ("1a", f"-----Original Message-----\n{FIELDS}\nold"),
    "date-in-the-middle": ("はい", f"{FOUR}前の文"),
    "date-first": ("はい", "日時：月曜日\n差出人：Agent\n宛先：op\n件名：x\n\n前の文"),
    "date-first-english": ("Yes", "Date: Monday\nFrom: Agent\nTo: op\n\nold"),
    "wrapped-subject": ("Yes", f"From: Agent\n{WRAPPED}Date: Monday\nTo: op\n\nold"),
    "wrapped-subject-date-first": ("Yes", f"Date: Monday\nFrom: Agent\n{WRAPPED}\nold"),
    "wrapped-japanese-subject": (
        "はい",
        "日時：月曜日\n差出人：Agent\n件名：長い件名の\n続き\n宛先：op\n\n前の文",
    ),
    "answer-below": ("", f"{FIELDS}\nold\n\nPlease wait for Monday."),
    "answer-below-an-old-signature": ("", f"{FIELDS}\nold\n-- \nAgent\n\n1a"),
    "two-signs-only": ("1a", "From: Agent\nSubject: x\n\nold"),
    "two-signs-only-japanese": ("はい", "件名：x\n差出人：Agent\n前の文"),
    "his-own-two-lines": ("Take the train.", "From: Tokyo\nTo: Osaka\nat noon"),
    "his-own-form": (
        "予約をお願いします。",
        "日時：1月5日 10:00\n差出人：担当者\n件名：会議室の予約\n宛先：会議室担当\n"
        "この時刻で確定してください。",
    ),
    "his-own-form-with-words-between": (
        "予約をお願いします。",
        "差出人：担当者\n件名：会議室の予約\n以下の時刻で確定してください。\n"
        "日時：1月5日 10:00\n宛先：会議室担当\n利用人数は20名です。",
    ),
    "his-own-drawn-line": (
        "予定は以下です。",
        "____________\n日時：1月5日 10:00\n場所：会議室\n確定をお願いします。",
    ),
}


@pytest.mark.parametrize("case", UNMARKED)
def test_a_head_without_marks_cuts_nothing_and_names_the_border(case):
    # Arrange
    above, below = UNMARKED[case]
    # Act
    body = strip_quoted(f"{above}\n{below}\n", AGENT)
    # Assert
    expected = f"{above}\n{BORDER}\n{below}".strip()
    assert body == expected.replace("-- \n", "--\n")


def test_the_border_is_named_once():
    # Arrange
    text = f"1a\n{FIELDS}\nold\n{FIELDS}\nolder\n"
    # Act
    body = strip_quoted(text)
    # Assert
    assert body.count(BORDER) == 1


def test_quoted_lines_below_the_border_are_still_shortened():
    # Arrange
    text = f"1a\n{FIELDS}\nold\n> older one\n> older two\n2b\n"
    # Act
    body = strip_quoted(text)
    # Assert
    assert body == f"1a\n{BORDER}\n{FIELDS}\nold\n> older two\n2b\n{_quoted(2)}"


def test_the_border_line_begins_as_its_readers_expect():
    # Arrange
    promised = "[border uncertain:"  # mail delivery splits a reply at this
    # Act
    lines = strip_quoted(f"1a\n{FIELDS}\nold").split("\n")
    # Assert
    assert [x for x in lines if x.startswith(promised)] == [BORDER]


@pytest.mark.parametrize(
    ("text", "beginning"),
    [
        ("1a\n> q", "[1 line marked as quoted;"),
        ("1a\n> q\n> r", "[2 lines marked as quoted;"),
        (
            f"1a\nBegin forwarded message:\n{FIELDS}\nold",
            "[a forwarded mail was not shown (",
        ),
    ],
)
def test_the_count_lines_begin_as_their_readers_expect(text, beginning):
    # Arrange
    mailbox = AGENT
    # Act
    last = strip_quoted(text, mailbox).split("\n")[-1]
    # Assert
    assert last.startswith(beginning)


FAKES = {
    "first-line": f"{BORDER}\n1a",
    "after-spaces": f"  \u3000{BORDER}\n1a",
    "other-words-and-case": "1a\n[Border uncertain: x]\n2b",
    "below-a-quote": f"> q\n{BORDER}\n1a",
    "in-a-quote": f"> {BORDER}\n1a",
    "unicode-line-break": f"1a\u2028{BORDER}\u2029x\n2b",
    "signs-that-are-dropped": "1a\n\u200b[bor\u200bder uncertain: x]",
    "count-of-quotes": "1a\n[3 lines marked as quoted; x]",
    "above-the-quote": "1a\n[above the quote: x]",
    "forward-notice": "1a\n[a forwarded mail was not shown (9 lines)]",
}


@pytest.mark.parametrize("case", FAKES)
def test_a_line_of_the_mail_cannot_pose_as_one_of_ours(case):
    # Arrange
    ours = ("[border uncertain", "[3 lines marked", "[a forwarded mail was", "[above")
    # Act
    body = strip_quoted(FAKES[case])
    # Assert
    assert [x for x in body.splitlines() if x.lower().startswith(ours)] == []


def test_a_line_that_poses_as_ours_is_still_shown():
    # Arrange
    text = f"1a\n{BORDER}\n2b"
    # Act
    body = strip_quoted(text)
    # Assert
    assert body == f"1a\n(written in the mail) {BORDER}\n2b"


# --- a forwarded mail stays hidden, for it may hold a password; it is counted --------

FORWARD_LINES = [
    "---------- Forwarded message ---------",
    "---------- Forwarded message: ----------",
    "-------- Forwarded Message --------",
    "--- Forwarded message from A ---",
    "---------- 転送メッセージ ----------",
    "---------- 転送メッセージ：----------",
    "Begin forwarded message:",
    "Begin forwarded message: x",
    "転送されたメッセージ",
    "転送されたメッセージ： x",
]


@pytest.mark.parametrize(
    "old", ["old\nPassword: invented", "> old\n> Password: invented"]
)
@pytest.mark.parametrize("line", FORWARD_LINES)
def test_a_forwarded_mail_is_hidden_and_counted(line, old):
    # Arrange
    text = f"1a\n\n{line}\n{FIELDS}\n{old}\n"
    # Act
    body = strip_quoted(text, AGENT)
    # Assert
    assert body == f"1a\n{NOTE} (7 lines)]"


def test_a_forwarded_mail_of_header_lines_only_is_announced():
    # Arrange
    text = f"1a\n---------- Forwarded message ----------\n{FIELDS}"
    # Act
    body = strip_quoted(text)
    # Assert
    assert body == f"1a\n{NOTE} (5 lines)]"


def test_every_word_above_a_forwarded_mail_is_shown():
    # Arrange
    above = f"first\n> q\n1a\n{FIELDS}\nstill his\n-- \nname\nlast"
    # Act
    body = strip_quoted(f"{above}\n{FORWARD_LINES[0]}\n{FIELDS}\nold")
    # Assert
    assert body == (
        f"first\n> q\n1a\n{BORDER}\n{FIELDS}\nstill his\n--\nname\nlast\n{_quoted(1)}\n{NOTE} (6 lines)]"
    )


@pytest.mark.parametrize(
    "line", [x for x in FORWARD_LINES if x[-1] != "x" and "A" not in x]
)
def test_a_plain_forward_line_hides_text_without_header_lines(line):
    # Arrange
    text = f"1a\n{line}\nPassword: invented"
    # Act
    body = strip_quoted(text)
    # Assert
    assert body == f"1a\n{NOTE} (2 lines)]"


def test_header_lines_below_make_an_unusual_line_a_forward():
    # Arrange
    text = "1a\n--- Forwarded message no. 3\n\nFrom: A\nDate: x\nPassword: invented"
    # Act
    body = strip_quoted(text)
    # Assert
    assert body == f"1a\n{NOTE} (4 lines)]"


@pytest.mark.parametrize("line", [*FORWARD_LINES, "--- Forwarded message handling ---"])
def test_below_a_forward_marked_as_quoted_his_words_are_shown(line):
    # Arrange
    quoted = "> From: A\n> Subject: x\n>\n> Password: invented"
    # Act
    body = strip_quoted(f"1a\n{line}\n\n{quoted}\n\nKeep it disabled.")
    # Assert
    assert body == f"1a\n{BORDER}\n{line}\nKeep it disabled.\n{_quoted(3)}"


@pytest.mark.parametrize(
    "line",
    [
        "--- Forwarded message handling ---",
        "--- 転送メッセージの扱い ---",
        "Begin forwarded message: use that exact label when you write the guide.",
        "転送されたメッセージ：この言葉を使ってください。",
        "--- Forwarded message rules ---\nTo: everybody",
    ],
)
def test_his_own_line_about_forwards_hides_nothing(line):
    # Arrange
    text = f"1a\n{line}\nPlease release it.\n\n2b"
    # Act
    body = strip_quoted(text)
    # Assert
    assert body == f"1a\n{BORDER}\n{line}\nPlease release it.\n\n2b"


@pytest.mark.parametrize(
    ("below", "his"),
    [
        ("From: guidance\nPlease release it.\nSubject: guidance", "Please release it."),
        ("> From: A\nPlease release it.\n> Subject: x", "Please release it."),
        ("> From: A\nSubject: release it", "Subject: release it"),
        (">> From: A\n> Subject: x\nPlease release it.", "Please release it."),
        ("From: guidance\n\nSubject: guidance\nrelease it", "release it"),
        ("From: guidance\n > sample\nSubject: keep\n\nrelease it", "release it"),
        ("From: guidance\n\u3000> sample\nSubject: keep\n\nrelease it", "release it"),
        ("From: guidance\n > Subject: x\n\nrelease it", "release it"),
    ],
)
def test_his_words_between_header_lines_are_not_hidden(below, his):
    # Arrange
    text = f"1a\n--- Forwarded message handling ---\n{below}"
    # Act
    body = strip_quoted(text)
    # Assert
    assert his in body.split("\n") and NOTE not in body


def test_an_indented_header_line_goes_on():
    # Arrange
    text = "1a\n--- Forwarded message no. 3\nSubject: long\n  goes on\nFrom: A\nPassword: x"
    # Act
    body = strip_quoted(text)
    # Assert
    assert body == f"1a\n{NOTE} (5 lines)]"


def test_a_sentence_about_a_forwarded_message_is_no_forward():
    # Arrange
    text = "転送されたメッセージは読みました。\n進めてください。"
    # Act
    body = strip_quoted(text)
    # Assert
    assert body == text


def test_the_notice_survives_a_configured_limit():
    # Arrange
    text = "x" * 50 + "\n" + f"{FORWARD_LINES[0]}\n{FIELDS}\nold"
    # Act
    body = strip_quoted(text, max_body_chars=10)
    # Assert
    assert body.endswith("was not shown (6 lines)]")


# --- through a whole message --------------------------------------------------------

CITE = '<blockquote type="cite">'
HTML_ANSWERS = {
    "between": (
        f"<div>{EN_HEAD.replace('<', '&lt;')}<br></div>{CITE}<p>1. merge it?</p>"
        f"</blockquote><p>1a</p>{CITE}<div>2. release<br>it?</div></blockquote>2b",
        f"{ABOVE.format(EN_HEAD)}\n> 1. merge it?\n1a\n> it?\n2b\n{_quoted(3)}",
    ),
    "nested": (
        f"{CITE}new{CITE}older</blockquote></blockquote><div>1a</div>",
        f"> older\n1a\n{_quoted(2)}",
    ),
    "history-at-the-end": (
        f"<p>1a</p>{CITE}<p>old</p><p>old</p></blockquote>",
        f"1a\n{_quoted(2)}",
    ),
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
    assert body == f"> shall we merge it today?\n1a\n{_quoted(2)}"


# --- 36 invented mails of an independent reviewer, kept as they were given ----------
# (Outlook, Gmail, iPhone) Old words may only stand below BORDER or in a quoted line.

HERE = Path(__file__).parent / "mail_matrix"
CASES = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
IDS = [case["case"] for case in CASES]


def _authored(case) -> str:
    raw = (HERE / case["message"]).read_bytes()
    message = email.message_from_bytes(raw, policy=email.policy.default)
    body = extract_reply_body(message, "agent@example.invalid", config=InboxConfig())
    return "\n".join(x for x in body.split("\n") if not x.lstrip().startswith(">"))


def test_all_mails_are_there():
    # Arrange
    names = {path.name for path in (HERE / "messages").glob("*.eml")}
    # Act
    used = {Path(case["message"]).name for case in CASES}
    # Assert
    assert used == names and len(CASES) == 36


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_no_new_word_is_lost(case):
    # Arrange
    words = case["expected_authored_contains"]
    # Act
    body = _authored(case)
    # Assert
    assert [x for x in words if x not in body] == []


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_no_old_word_stands_above_the_border(case):
    # Arrange
    words = case["expected_authored_excludes"]
    # Act
    above = _authored(case).split(BORDER)[0]
    # Assert
    assert [x for x in words if x in above] == []
