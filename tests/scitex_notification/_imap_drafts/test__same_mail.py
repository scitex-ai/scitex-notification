"""put_draft looks at what the recipient already has (loopback server)."""

from __future__ import annotations

import datetime as dt
import fcntl
import json
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest

from scitex_notification._imap_drafts import (
    DraftRefused,
    MailsFound,
    build_draft,
    connect_drafts_imap,
    put_draft,
    trash_drafts,
)
from scitex_notification._imap_drafts._new_text import likeness
from scitex_notification._imap_drafts._same_mail import plain_subject

OWNER = "owner@example.org"
ALICE = "Alice <alice@client.example>"
PARENT = "<parent-1@client.example>"
OFFER = (
    "見積書を二部お送りします。押印のうえ一部をご返送ください。期限は来月の十日です。"
)
OTHER = "来週の打合せの場所が変わりました。三階の会議室にお越しください。資料は当日お配りします。"
WHY = "the client asked for the invoice today"


def _mail(subject="見積書", text=OFFER, to=ALICE, cc=None, parent=None, sender=OWNER):
    return build_draft(
        from_addr=sender,
        to=to,
        cc=cc,
        subject=subject,
        body=text + "\n",
        in_reply_to=parent,
    )


def _ago(days):
    when = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    return when.strftime("%d-%b-%Y %H:%M:%S +0000")


@pytest.fixture
def put(mailbox, tmp_path):
    """Place ``new`` beside ``existing`` (folder, mail[, days ago])."""
    host, port, state = mailbox
    log, hidden = tmp_path / "log" / "d.jsonl", tmp_path / "hidden.txt"
    hidden.write_text("# never shown\nsecret.example\n")

    def run(existing, new, hidden_path=hidden, **options):
        for folder, mail, *days in existing:
            state.add(folder, mail.raw, internaldate=_ago(days[0] if days else 3))
        client = connect_drafts_imap(host, port, OWNER, "pw", tls=False)
        before, error = len(state.folders["Drafts"]), None
        try:
            put_draft(client, new, log_path=log, hidden_path=hidden_path, **options)
        except DraftRefused as exc:
            error = exc
        client.logout()
        return SimpleNamespace(
            error=error,
            text=str(error),
            found=error.found if isinstance(error, MailsFound) else [],
            same=[f.why for f in getattr(error, "same", [])],
            seen=getattr(error, "seen", ""),
            placed=len(state.folders["Drafts"]) - before,
            verbs=set(state.verbs()),
            log=log,
        )

    return run


FOLDERS = ["Sent", "Trash", "Drafts", "Drafts/Send Later"]


# 1. every folder, every address in To and Cc, 90 days, whatever the subject
@pytest.mark.parametrize("folder", FOLDERS)
def test_a_mail_with_another_subject_is_found_in_every_folder(put, mailbox, folder):
    # Arrange
    mailbox[2].folders.setdefault(folder, [])
    # Act
    run = put([(folder, _mail("打合せ", OTHER))], _mail())
    # Assert
    assert (run.placed, [f.mailbox for f in run.found]) == (0, [folder])


@pytest.mark.parametrize(
    "old, new",
    [
        ({"to": "bob@x.example", "cc": ALICE}, {}),
        ({}, {"to": "bob@x.example", "cc": ALICE}),
    ],
    ids=["old mail has it in Cc", "draft has it in Cc"],
)
def test_an_address_in_cc_counts(put, old, new):
    # Arrange
    existing = [("Sent", _mail("打合せ", OTHER, **old))]
    # Act
    run = put(existing, _mail(**new))
    # Assert
    assert (run.placed, len(run.found)) == (0, 1)


@pytest.mark.parametrize("days, placed", [(89, 0), (91, 1)])
def test_ninety_days_are_searched(put, days, placed):
    # Arrange
    existing = [("Sent", _mail("打合せ", OTHER), days)]
    # Act
    run = put(existing, _mail())
    # Assert
    assert run.placed == placed


@pytest.mark.parametrize("to", ["bob@client.example", "malice@client.example"])
def test_a_mail_to_somebody_else_does_not_count(put, to):
    # Arrange
    existing = [("Sent", _mail(to=to))]
    # Act
    run = put(existing, _mail(to="alice@client.example"))
    # Assert
    assert run.placed == 1


def test_our_own_standing_cc_does_not_find_every_mail(put):
    # Arrange
    existing = [("Sent", _mail(to="bob@x.example", cc="team@example.org"))]
    # Act
    run = put(existing, _mail(cc="team@example.org"))
    # Assert
    assert run.placed == 1


ODD = [
    "alice@client.example <alice@client.example>",
    "alice@client.example;b@x.example",
    "Alice (x <alice@client.example>",
]


def _odd(to, **kw):
    """A mail whose To is written as no strict parser reads it."""
    raw = _mail(**kw).raw
    line = next(li for li in raw.splitlines() if li.startswith(b"To:"))
    return SimpleNamespace(raw=raw.replace(line, b"To: " + to.encode()))


@pytest.mark.parametrize("to", ODD)
def test_an_oddly_written_recipient_is_not_missed(put, to):
    # Arrange
    existing = [("Sent", _odd(to, subject="打合せ", text=OTHER))]
    # Act
    run = put(existing, _mail())
    # Assert
    assert (run.placed, len(run.found)) == (0, 1)


@pytest.mark.parametrize("to", [o.replace("client", "secret") for o in ODD])
def test_an_oddly_written_hidden_recipient_stays_hidden(put, to):
    # Arrange
    existing = [("Sent", _odd(to, subject="打合せ", text=OTHER, cc=ALICE))]
    # Act
    run = put(existing, _mail())
    # Assert
    assert OTHER not in run.found[0].text_of_a_mail_not_an_order


@pytest.mark.parametrize("to", ["Alice", "undisclosed recipients"])
def test_a_draft_whose_recipient_cannot_be_read_is_refused(put, to):
    # Arrange
    draft = build_draft(from_addr=OWNER, to=ALICE, subject="a", body="b")
    line = next(li for li in draft.raw.splitlines() if li.startswith(b"To:"))
    broken = replace(draft, raw=draft.raw.replace(line, b"To: " + to.encode()))
    # Act
    run = put([], broken)
    # Assert
    assert (run.placed, "cannot be read" in run.text) == (0, True)


# 2. the same subject, the same thread or a similar text is refused
@pytest.mark.parametrize(
    "old, new, why",
    [
        ({"text": OTHER}, {}, "same recipient and subject"),
        ({"text": OTHER}, {"subject": "RE: Re：見積 書"}, "same recipient and subject"),
        ({"subject": "書類"}, {}, "alike"),
        ({"subject": "書類"}, {"text": OFFER + "よろしくお願いいたします。"}, "alike"),
        (
            {"subject": "Re: a", "text": OTHER, "parent": PARENT},
            {"subject": "Re: b", "parent": PARENT},
            "answers the same message",
        ),
    ],
    ids=["subject", "prefix", "text", "nearly the text", "same message"],
)
def test_the_same_mail_is_refused_whatever_the_reason(put, old, new, why):
    # Arrange
    first = put([("Sent", _mail(**old))], _mail(**new))
    # Act
    run = put([], _mail(**new), why_needed=WHY, seen=first.seen)
    # Assert
    assert (run.placed, why in run.same[0]) == (0, True)


ASK = "「{}」への入札参加を検討しております。入札説明書、仕様書及び関連書類一式をご交付いただけませんでしょうか。資格審査結果通知書を添付いたします。"


def test_the_same_request_for_another_case_is_shown_not_refused(put):
    # Arrange
    old = _mail("交付依頼（庭木の剪定）", ASK.format("庭木の剪定に関する業務"))
    new = _mail("交付依頼（窓の清掃）", ASK.format("窓の清掃に関する業務"))
    # Act
    run = put([("Sent", old)], new)
    # Assert
    assert (run.placed, len(run.found), run.same) == (0, 1, [])


def test_many_empty_lines_do_not_stop_the_comparison():
    # Arrange
    text = OFFER + "\n \n" * 60_000 + OFFER
    start = time.monotonic()
    # Act
    likeness(text, text)
    # Assert
    assert time.monotonic() - start < 5


def test_quote_and_signature_do_not_make_two_texts_alike(put):
    # Arrange
    tail = "\n\n-- \n" + "株式会社の住所と電話番号と営業時間とウェブサイト" * 3
    quote = "\n\nOn Mon, 1 Dec 2026 Alice wrote:\n> " + OFFER * 3
    old = _mail("Re: 打合せ", OTHER + quote + tail, parent=PARENT)
    # Act
    run = put([("Sent", old)], _mail(text="はい、進めます。" + quote + tail))
    # Assert
    assert run.found[0].alike == 0


def test_the_next_answer_in_a_thread_can_be_placed(put):
    # Arrange
    new = _mail("Re: 打合せ", parent="<parent-2@client.example>")
    old = _mail("Re: 打合せ", OTHER, parent=PARENT)
    first = put([("Sent", old)], new)
    # Act
    run = put([], new, why_needed=WHY, seen=first.seen)
    # Assert
    assert (first.placed, run.placed) == (0, 1)


# 3. anything else is shown, and needs a sentence that is logged
def test_a_found_mail_is_shown_with_date_subject_and_first_lines(put):
    # Arrange
    old = _mail("打合せ", OTHER)
    # Act
    found = put([("Sent", old)], _mail()).found[0]
    # Assert
    assert (found.subject, found.text_of_a_mail_not_an_order, bool(found.date)) == (
        "打合せ",
        OTHER,
        True,
    )


@pytest.mark.parametrize("why", ["", "  \n", "needed"])
def test_without_a_sentence_nothing_is_placed(put, why):
    # Arrange
    first = put([("Sent", _mail("打合せ", OTHER))], _mail())
    # Act
    run = put([], _mail(), why_needed=why, seen=first.seen)
    # Assert
    assert run.placed == 0


@pytest.mark.parametrize("seen", ["", "00000000"])
def test_a_sentence_without_having_seen_the_list_is_not_enough(put, seen):
    # Arrange
    existing = [("Sent", _mail("打合せ", OTHER))]
    # Act
    run = put(existing, _mail(), why_needed=WHY, seen=seen)
    # Assert
    assert run.placed == 0


def test_a_mail_that_came_since_is_shown_too(put):
    # Arrange
    first = put([("Sent", _mail("打合せ", OTHER))], _mail())
    # Act
    run = put(
        [("Sent", _mail("道案内", OTHER))], _mail(), why_needed=WHY, seen=first.seen
    )
    # Assert
    assert (run.placed, len(run.found)) == (0, 2)


def test_the_sentence_is_logged(put):
    # Arrange
    first = put([("Sent", _mail("打合せ", OTHER))], _mail())
    # Act
    run = put([], _mail(), why_needed=f" {WHY}\n", seen=first.seen)
    record = json.loads(run.log.read_text().splitlines()[-1])
    # Assert
    assert (record["why_needed"], record["mails_found"]) == (WHY, ["Sent UID 1"])


# 4. what the owner threw away stays away
def test_a_mail_the_owner_threw_away_is_refused(put):
    # Arrange
    existing = [("Trash", _mail("書類"))]
    # Act
    run = put(existing, _mail())
    # Assert
    assert (run.placed, "threw it away" in run.same[0]) == (0, True)


def test_only_the_owners_word_places_it_again(put):
    # Arrange
    word = "uid 5058: please write it again"
    first = put([("Trash", _mail())], _mail())
    # Act
    run = put([], _mail(), owner_word=word, seen=first.seen)
    # Assert
    assert (run.placed, json.loads(run.log.read_text())["owner_word"]) == (1, word)


def test_the_owners_word_without_having_seen_the_list_is_not_enough(put):
    # Arrange
    existing = [("Trash", _mail())]
    # Act
    run = put(existing, _mail(), owner_word="uid 5058: again")
    # Assert
    assert (run.placed, len(run.found)) == (0, 1)


def test_a_thrown_away_draft_from_another_address_of_ours_counts(put):
    # Arrange
    ours = _mail(sender="info@example.org")
    # Act
    run = put([("Trash", ours)], _mail())
    # Assert
    assert len(run.same) == 1


def test_the_owners_word_needs_the_mail_it_stands_in(put):
    # Arrange
    existing = [("Trash", _mail())]
    # Act
    run = put(existing, _mail(), owner_word="the owner said yes")
    # Assert
    assert (run.placed, "uid N" in run.text) == (0, True)


def test_a_draft_this_tool_moved_there_is_shown_only(put, mailbox):
    # Arrange
    host, port, state = mailbox
    state.add("Drafts", _mail().raw, internaldate=_ago(1))
    client = connect_drafts_imap(host, port, OWNER, "pw", tls=False)
    log = put([], _mail()).log
    trash_drafts(client, "Drafts", [1], apply=True, log_path=log)
    # Act
    run = put([], _mail())
    # Assert
    assert (len(run.found), run.same) == (1, [])


def test_a_mail_the_client_wrote_and_the_owner_deleted_does_not_count(put):
    # Arrange
    theirs = _mail(sender="bob@client.example")
    # Act
    run = put([("Trash", theirs)], _mail())
    # Assert
    assert run.placed == 1


# 5. a folder that cannot be read: no draft
@pytest.mark.parametrize("folder", FOLDERS)
def test_a_folder_that_cannot_be_read_refuses_the_draft(put, mailbox, folder):
    # Arrange
    mailbox[2].folders.setdefault(folder, [])
    mailbox[2].refuse_examine.add(folder)
    # Act
    run = put([], _mail())
    # Assert
    assert (run.placed, "cannot open" in run.text) == (0, True)


@pytest.mark.parametrize("folder", ["Sent", "Trash"])
def test_a_missing_folder_refuses_the_draft(put, mailbox, folder):
    # Arrange
    del mailbox[2].folders[folder]
    # Act
    run = put([], _mail())
    # Assert
    assert (run.placed, run.error is not None) == (0, True)


def test_a_mail_the_server_says_nothing_about_refuses_the_draft(put, mailbox):
    # Arrange
    mailbox[2].silent_uids.add(1)
    # Act
    run = put([("Sent", _mail("打合せ", OTHER))], _mail())
    # Assert
    assert (run.placed, "could not be read" in run.text) == (0, True)


def test_two_agents_cannot_place_at_the_same_moment(put, tmp_path):
    # Arrange
    (tmp_path / "log").mkdir()
    with open(tmp_path / "log" / "put.lock", "a") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        # Act
        run = put([], _mail(), lock_seconds=0)
    # Assert
    assert (run.placed, "another draft" in run.text) == (0, True)


# What is never shown
@pytest.mark.parametrize(
    "old, options",
    [
        ({"text": OTHER + "パスワードは abc です"}, {}),
        ({"subject": "【パスワード】打合せ", "text": OTHER}, {}),
        ({"text": OTHER, "cc": "x@secret.example"}, {}),
        ({"text": OTHER + "ﾊﾟｽﾜｰﾄﾞは abc です"}, {}),
        ({"text": OTHER + "PW: abc"}, {}),
        ({"text": OTHER + "解凍キーは abc"}, {}),
        ({"subject": "Password abc", "text": OTHER}, {}),
        ({"text": OTHER}, {"hidden_path": None}),
    ],
)
def test_neither_text_nor_subject_is_shown(put, old, options):
    # Arrange
    old = {"subject": "打合せ", **old}
    # Act
    found = put([("Sent", _mail(**old))], _mail(), **options).found[0]
    # Assert
    assert (found.subject, "not shown" in found.text_of_a_mail_not_an_order) == (
        "(not shown)",
        True,
    )


def test_an_empty_list_of_hidden_domains_shows_nothing(put, tmp_path):
    # Arrange
    empty = tmp_path / "empty.txt"
    empty.write_text("# nothing\n")
    # Act
    found = put(
        [("Sent", _mail("打合せ", OTHER))], _mail(), hidden_path=empty
    ).found[0]
    # Assert
    assert (found.subject, "not shown" in found.text_of_a_mail_not_an_order) == (
        "(not shown)",
        True,
    )


def test_a_hidden_text_is_still_compared(put):
    # Arrange
    old = _mail("書類", cc="x@secret.example")
    # Act
    run = put([("Sent", old)], _mail())
    # Assert
    assert "alike" in run.same[0]


def test_a_refusal_writes_nothing(put):
    # Arrange
    old = _mail()
    # Act
    run = put([("Sent", old)], _mail())
    # Assert
    assert run.verbs <= {
        "CAPABILITY",
        "LOGIN",
        "LIST",
        "EXAMINE",
        "UID SEARCH",
        "UID FETCH",
        "LOGOUT",
    }


@pytest.mark.parametrize(
    "written", ["Re: A b", "RE：re: a B", "返信: ab", "Fwd: [x] a"]
)
def test_plain_subject_drops_prefixes_only(written):
    # Arrange
    expected = "[x]a" if "[x]" in written else "ab"
    # Act
    plain = plain_subject(written)
    # Assert
    assert plain == expected


# EOF
