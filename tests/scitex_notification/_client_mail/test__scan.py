"""Which mails are found, through the command, on a real TLS server."""

from __future__ import annotations

import json
import ssl

import pytest

from scitex_notification._client_mail import ReadRefused, scan_case
from scitex_notification._imap_archiver import GuardedIMAP4_SSL

from .conftest import CLIENT, OWNER, PASSWORD, make, results

COUSIN = "colleague@sub.client.example.com"
NOTHING = "no mail of this case\n"


@pytest.mark.parametrize("folder", ["INBOX", "Archive", "Deleted"])
def test_a_mail_is_found_in_every_folder(desk, folder):
    # Arrange
    desk.state.add(folder, make())
    # Act
    numbers = desk.numbers()
    # Assert
    assert len(numbers) == 1


def test_the_trash_is_named_by_its_special_use(desk):
    # Arrange
    desk.state.add("Deleted", make())
    # Act
    output = desk.run("list", "case-1").output
    # Assert
    assert "| Deleted (Trash) |" in output


@pytest.mark.parametrize(
    "mail",
    [
        # look-alike senders, all with the words of the case
        make(sender="a@client.example.com.attacker.example"),
        make(sender="a@notclient.example.com"),
        make(sender='"contact@client.example.com" <a@attacker.example>'),
        make(sender="contact@client.example.com, a@attacker.example"),
        make(sender="a@attacker.example", extra=f"Reply-To: {CLIENT}\r\n"),
        make(sender="a@attacker.example", extra=f"Sender: {CLIENT}\r\n"),
        # the listed domain, but another matter
        make(sender=COUSIN, subject="salary list"),
        # the exact address, another matter, not confirmed
        make(subject="lunch", auth=results(CLIENT, "fail", "fail")),
        # another client's case
        make(sender="other@second.example.com", subject="[R-0002] offer"),
    ],
)
def test_of_other_mail_nothing_is_said(desk, mail):
    # Arrange
    desk.state.add("INBOX", mail)
    # Act
    output = desk.run("list", "case-1").output
    # Assert
    assert output == NOTHING


def test_mail_before_the_first_day_does_not_exist(desk):
    # Arrange
    desk.state.add("INBOX", make(), date="30-Nov-2026 23:59:00 +0000")
    # Act
    output = desk.run("list", "case-1").output
    # Assert
    assert output == NOTHING


def test_an_encoded_and_folded_subject_matches(desk):
    # Arrange
    subject = "=?utf-8?B?44CQ77yy77yN?=\r\n =?utf-8?B?77yQ77yQ77yQ77yR44CR?="
    desk.state.add("INBOX", make(subject=subject))
    # Act
    numbers = desk.numbers()
    # Assert
    assert len(numbers) == 1


def test_a_confirmed_answer_in_the_thread_belongs_to_the_case(desk):
    # Arrange
    desk.state.add("INBOX", make(mid="m1"))
    answer = "In-Reply-To: <m1@client.example.com>\r\n"
    desk.state.add("Archive", make("about the date", mid="m2", extra=answer))
    follow = "References: <x@y.example> <m2@client.example.com>\r\n"
    desk.state.add("INBOX", make("one more thing", mid="m3", extra=follow))
    # Act
    numbers = desk.numbers()
    # Assert
    assert len(numbers) == 3


def test_an_answer_from_another_address_of_the_domain_does_not(desk):
    # Arrange
    desk.state.add("INBOX", make(mid="m1"))
    answer = "In-Reply-To: <m1@client.example.com>\r\n"
    desk.state.add("INBOX", make("private", COUSIN, mid="m2", extra=answer))
    # Act
    output = desk.run("list", "case-1").output
    # Assert
    assert COUSIN not in output


def test_a_forged_mail_cannot_pull_another_into_the_case(desk):
    # Arrange
    forged = make(mid="other", auth=results(CLIENT, "fail", "fail"))
    desk.state.add("INBOX", forged)
    answer = "In-Reply-To: <other@client.example.com>\r\n"
    desk.state.add("INBOX", make("salary list", mid="m2", extra=answer))
    # Act
    output = desk.run("list", "case-1").output
    # Assert
    assert "salary" not in output


def test_another_confirmed_mail_of_an_exact_address_is_a_date_only(desk):
    # Arrange
    desk.state.add("INBOX", make("lunch"))
    # Act
    output = desk.run("list", "case-1").output
    # Assert
    assert output == NOTHING + "1 more mail from a listed sender, 2026-12-10\n"


def test_a_copy_in_a_second_folder_is_listed_once(desk):
    # Arrange
    desk.state.add("INBOX", make())
    desk.state.add("Archive", make())
    # Act
    numbers = desk.numbers()
    # Assert
    assert len(numbers) == 1


def test_a_number_stays_when_mail_is_moved_and_more_arrives(desk):
    # Arrange
    desk.state.add("INBOX", make(mid="m1"))
    before = desk.numbers()
    desk.state.folders["Deleted"] = desk.state.folders["INBOX"]
    desk.state.folders["INBOX"] = []
    desk.state.add("INBOX", make(mid="m0"), date="02-Dec-2026 10:00:00 +0000")
    # Act
    after = desk.numbers()
    # Assert
    assert after[1:] == before


def test_a_forged_twin_does_not_hide_the_genuine_mail(desk):
    # Arrange
    desk.state.add("INBOX", make(auth=results(CLIENT, "fail", "fail")))
    desk.state.add("INBOX", make())
    # Act
    numbers = desk.numbers()
    # Assert
    assert len(set(numbers)) == 2


def test_a_folder_that_does_not_open_is_reported_without_its_name(desk):
    # Arrange
    desk.state.folders["Family"] = []
    desk.state.broken.add("Family")
    # Act
    output = desk.run("list", "case-1").output
    # Assert
    assert ("1 folder(s) could not" in output, "Family" in output) == (True, False)


def test_only_reading_commands_are_sent(desk):
    # Arrange
    desk.state.add("INBOX", make())
    # Act
    desk.read()
    # Assert
    assert {c.split(" ")[0] for c in desk.state.commands} == {
        "CAPABILITY",
        "LOGIN",
        "LIST",
        "EXAMINE",
        "UID",
        "LOGOUT",
    }


def test_no_flag_changes(desk):
    # Arrange
    desk.state.add("INBOX", make(), flags={"\\Flagged"})
    desk.state.add("Archive", make(mid="m2"))
    before = desk.state.flags()
    # Act
    desk.read()
    # Assert
    assert desk.state.flags() == before


def test_bodies_of_other_mail_are_never_fetched(desk):
    # Arrange
    desk.state.add("INBOX", make(subject="lunch"))
    desk.state.add("INBOX", make())
    # Act
    desk.read()
    # Assert
    assert [c for c in desk.state.commands if c.endswith("BODY.PEEK[])")] == [
        "UID FETCH 2 (UID BODY.PEEK[])"
    ]


@pytest.fixture
def guarded(desk, certificate):
    context = ssl.create_default_context(cafile=str(certificate[0]))
    port = int(desk.env["SCITEX_NOTIFICATION_CLIENT_MAIL_IMAP_PORT"])
    client = GuardedIMAP4_SSL("127.0.0.1", port, ssl_context=context, timeout=10)
    client.login(OWNER, PASSWORD)
    yield client
    client.logout()


@pytest.mark.parametrize(
    "attempt",
    [
        lambda c: c.uid("STORE", "1", "+FLAGS", "(\\Seen)"),
        lambda c: c.uid("MOVE", "1", "Archive"),
        lambda c: c.uid("COPY", "1", "Archive"),
        lambda c: c.uid("FETCH", "1", "(BODY[])"),
        lambda c: c.select("INBOX"),
        lambda c: c.expunge(),
        lambda c: c.append("INBOX", None, None, b"x"),
        lambda c: c.delete("Archive"),
    ],
)
def test_the_client_refuses_to_change_anything(guarded, attempt):
    # Arrange
    guarded.select("INBOX", readonly=True)
    # Act
    # Assert
    with pytest.raises(PermissionError):
        attempt(guarded)


def test_an_unguarded_client_is_refused():
    # Arrange
    client = object()
    # Act
    # Assert
    with pytest.raises(ReadRefused, match="guarded"):
        scan_case(client, None, "mail.example.org")


@pytest.mark.parametrize(
    "subject",
    ["[R-00012] other matter", "AR-0001", "R-0001a", "R-0001\u200b2", "1Network test"],
)
def test_the_number_of_a_neighbouring_case_does_not_match(desk, subject):
    # Arrange
    desk.state.add("INBOX", make(subject=subject, sender=COUSIN))
    # Act
    output = desk.run("list", "case-1").output
    # Assert
    assert output.startswith(NOTHING)


@pytest.mark.parametrize(
    "subject",
    [
        "R-0001",
        "Re:R-0001: two questions",
        "案件R-0001について",
        "R-0001 files",
        "R - 0001",
    ],
)
def test_the_number_of_the_case_matches_between_other_text(desk, subject):
    # Arrange
    desk.state.add("INBOX", make(subject=subject, sender=COUSIN))
    # Act
    numbers = desk.numbers()
    # Assert
    assert len(numbers) == 1


def test_a_japanese_word_matches_inside_a_longer_one(desk):
    # Arrange
    desk.edit('"Network test"', '"通信試験"')
    desk.state.add("INBOX", make(subject="新通信試験結果", sender=COUSIN))
    # Act
    numbers = desk.numbers()
    # Assert
    assert len(numbers) == 1


def test_a_folder_line_nobody_can_read_is_said(desk):
    # Arrange
    desk.state.odd_folder_line = "() odd INBOX/Folder"
    desk.state.add("INBOX", make())
    # Act
    output = desk.run("list", "case-1").output
    # Assert
    assert "1 folder(s) could not be opened" in output


@pytest.mark.parametrize(
    "word, subject",
    [
        ("R-0001", "R-0001-2"),
        ("R-0001", "[R-0001－2] offer"),
        ("R-0001", "R-0001‐2"),
        ("R-0001", "R-0001 - 2"),
        ("R-0001", "R-0001.5"),
        ("R-0001", "R-0001_2"),
        ("R-0001", "R-0001/2"),
        ("R-0001", "R-0001-A"),
        ("R-0001", "AB-R-0001"),
        ("R-0001-2", "R-0001"),
        ("R-0001-2", "R-0001-23"),
        ("R-0001-2", "R-0001-2-1"),
    ],
)
def test_a_longer_or_shorter_number_is_another_case(desk, word, subject):
    # Arrange
    desk.edit('"R-0001"', f'"{word}"')
    desk.state.add("INBOX", make(subject=subject, sender=COUSIN))
    # Act
    output = desk.run("list", "case-1").output
    # Assert
    assert output.startswith(NOTHING)


@pytest.mark.parametrize(
    "subject",
    [
        "R-0001 - question",
        "R-0001. Question",
        "Re: R-0001/R-0003",
        "R-0001-2 and R-0001",
        "Pre-network test-2",
    ],
)
def test_the_whole_number_between_other_signs_still_matches(desk, subject):
    # Arrange
    desk.state.add("INBOX", make(subject=subject, sender=COUSIN))
    # Act
    numbers = desk.numbers()
    # Assert
    assert len(numbers) == 1


@pytest.mark.parametrize("dash", "\u2010\u2011\u2012\u2013\u2014\u2212\uff0d")
def test_a_number_written_with_another_dash_is_found(desk, dash):
    # Arrange
    desk.state.add("INBOX", make(subject=f"R{dash}0001 offer", sender=COUSIN))
    # Act
    numbers = desk.numbers()
    # Assert
    assert len(numbers) == 1


LEFT_OUT = "left out because the case number is followed by another number"


@pytest.mark.parametrize(
    "subject",
    ["R-0001-2 offer", "R-0001 2 files", "R-0001No.2", "R-0001-A", "[R-0001](2)"],
)
def test_a_mail_left_out_for_its_number_is_a_date_and_uid(desk, subject):
    # Arrange
    desk.state.add("INBOX", make(subject=subject, sender=COUSIN))
    # Act
    output = desk.run("list", "case-1").output
    # Assert
    assert output == NOTHING + (
        f"1 mail from this sender was {LEFT_OUT}: 2026-12-10 uid 1\n"
    )


def test_mails_left_out_for_their_number_share_one_line(desk):
    # Arrange
    desk.state.add("INBOX", make("R-0001-2 offer", COUSIN, mid="m1"))
    desk.state.add("INBOX", make("R-0001-3 offer", COUSIN, mid="m2"))
    # Act
    output = desk.run("list", "case-1").output
    # Assert
    assert output == NOTHING + (
        f"2 mails from this sender were {LEFT_OUT}: "
        "2026-12-10 uid 1, 2026-12-10 uid 2\n"
    )


def test_a_left_out_mail_of_an_exact_address_is_named_once(desk):
    # Arrange
    desk.state.add("INBOX", make("R-0001-2 offer"))
    # Act
    output = desk.run("list", "case-1").output
    # Assert
    assert "more mail" not in output


def test_a_left_out_mail_is_a_date_and_uid_for_a_program(desk):
    # Arrange
    desk.state.add("INBOX", make("R-0001-2 offer", COUSIN))
    # Act
    data = json.loads(desk.run("list", "case-1", "--json").output)
    # Assert
    assert data["left_out_for_another_number"] == [{"date": "2026-12-10", "uid": 1}]


@pytest.mark.parametrize("subject", ["R-00012 offer", "R-0002 offer", "salary 2"])
def test_a_mail_with_quite_another_number_is_not_mentioned(desk, subject):
    # Arrange
    desk.state.add("INBOX", make(subject, COUSIN))
    # Act
    output = desk.run("list", "case-1").output
    # Assert
    assert output == NOTHING


def test_a_left_out_mail_of_another_sender_is_not_mentioned(desk):
    # Arrange
    desk.state.add("INBOX", make("R-0001-2 offer", "a@attacker.example"))
    # Act
    output = desk.run("list", "case-1").output
    # Assert
    assert output == NOTHING


# EOF
