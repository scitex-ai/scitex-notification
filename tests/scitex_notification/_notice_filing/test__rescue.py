"""End to end against the loopback IMAP server: our notices leave junk for INBOX."""

from __future__ import annotations

import json
import stat

import pytest

from scitex_notification._imap_archiver import GuardedIMAP4
from scitex_notification._notice_filing import (
    FilingRefused,
    describe_rescue,
    find_junk_folder,
    is_reserved_folder,
    rescue_notices,
    rescue_wanted,
    sender_verified,
)

from .conftest import ARRIVED, OWNER, PARENT, SENDER, Message, connect, notice, seed

MUTATING = ("STORE", "COPY", "EXPUNGE", "APPEND", "CREATE", "DELETE", "CLOSE", "RENAME")
JUNK = "junk"
AUTHSERV = "mx.example.org"
SPAM = (
    b"From: Prize Office <win@spam.example>\r\nTo: owner@example.org\r\n"
    b"Subject: You won\r\nMessage-ID: <spam-1@spam.example>\r\n\r\nclick\r\n"
)
PASS = (
    "Authentication-Results: mx.example.org; spf=pass smtp.mailfrom=example.org;"
    " dkim=pass header.d=example.org; dmarc=pass header.from=example.org\r\n"
)
_AR = "Authentication-Results: mx.example.org; "
_SUBMISSION = "Received: from mail.example.org by mx.example.org with ESMTPSA; Sat, 6 Dec 2026 00:00:00 +0000\r\n"
UNPROVEN = {
    "untrusted-verifier": "Authentication-Results: other.example; dkim=pass header.d=example.org\r\n",
    "auth-without-trace": _AR + f"auth=pass smtp.auth={SENDER}\r\n",
    "auth-wrong-account": _SUBMISSION
    + _AR
    + "auth=pass smtp.auth=other@example.org\r\n",
    "auth-with-dkim-fail": _SUBMISSION
    + _AR
    + f"auth=pass smtp.auth={SENDER}; dkim=fail\r\n",
    "auth-ordinary-smtp-hop": _SUBMISSION.replace("ESMTPSA", "ESMTPS")
    + _AR
    + f"auth=pass smtp.auth={SENDER}\r\n",
    "no-header": "",
    "dkim-fail": _AR + "dkim=fail header.d=example.org\r\n",
    "dmarc-fail-dkim-pass": (
        _AR + "dkim=pass header.d=example.org; dmarc=fail header.from=example.org\r\n"
    ),
    "spf-only": _AR + "spf=pass smtp.mailfrom=example.org\r\n",
    "other-domain": (
        _AR + "dkim=pass header.d=evil.example; dmarc=pass header.from=evil.example\r\n"
    ),
    "lookalike-domain": _AR + "dkim=pass header.d=notexample.org\r\n",
    "pass-without-domain": _AR + "dkim=pass\r\n",
    "forged-second-header": (
        _AR + "dkim=fail header.d=example.org\r\n"
        "Authentication-Results: sender.example; dkim=pass header.d=example.org\r\n"
    ),
}


def ours(uid, agent="office", auth=PASS, extra="", **options):
    """One of our notices as the receiving server stored it, with its verdict."""
    return notice(uid, agent, extra=auth + extra, **options)


FILTERED = ours(24).replace(
    b"Subject:", b"X-Spam-Status: Yes, score=7.1\r\nX-Other: private\r\nSubject:"
)


def seed_junk(state, **options):
    """The filing fixture, plus a junk folder.

    junk: UID 1 our office notice (unread), 2 our affairs notice (read), 3 real
    spam, 4 a notice naming the keeper, 5 our display name from a stranger's
    address, 6 a notice to someone else, 7 our notice with filter headers,
    8 our From and his To but no authentication verdict. UIDs 1, 2 and 7
    carry a dkim/dmarc pass for the sender's domain.
    """
    seed(state, **options)
    state.folders[JUNK] = []
    state.folders["Archive/junk"] = []
    for uid, raw, flags in (
        (1, ours(21), ()),
        (2, ours(22, "affairs"), ("\\Seen",)),
        (3, SPAM, ()),
        (4, ours(23, extra="Cc: keeper@scitex.ai\r\n"), ()),
        (5, ours(25, sender="stranger@example.org"), ()),
        (6, ours(26, to="someone@example.org"), ()),
        (7, FILTERED, ()),
        (8, ours(27, auth=""), ()),
    ):
        state.add(JUNK, Message(uid, set(flags), raw, ARRIVED))


def rescue(server, tmp_path, **overrides):
    """One rescue run against the loopback server; logs out afterwards."""
    client = connect(server)
    options = dict(
        junk=JUNK,
        authserv=AUTHSERV,
        sender=SENDER,
        owner=OWNER,
        log_path=tmp_path / "logs" / "filing.jsonl",
    )
    options.update(overrides)
    try:
        return rescue_notices(client, **options)
    finally:
        client.logout()


def refusal(server, tmp_path, **overrides) -> str:
    """The refusal's message, or "" when the run was not refused."""
    try:
        rescue(server, tmp_path, **overrides)
    except FilingRefused as exc:
        return str(exc)
    return ""


def test_dry_run_plans_only_our_own_notices(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path)
    # Assert
    assert plan.to_move == [1, 2, 7]


def test_dry_run_counts_the_rest(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path)
    # Assert
    assert (plan.found, plan.other_count, plan.protected) == (8, 3, 1)


def test_dry_run_moves_nothing(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path)
    # Assert
    assert state.uids(JUNK) == [1, 2, 3, 4, 5, 6, 7, 8]


def test_dry_run_never_selects_a_mailbox_for_writing(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path)
    # Assert
    assert not [line for line in state.commands if " SELECT " in line]


def test_our_notices_are_listed_with_date_from_and_subject(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path)
    # Assert
    assert plan.ours[0].as_dict() == {
        "uid": 1,
        "date": "2026-12-06T09:00:00+00:00",
        "from": f'"SciTeX Agent (office)" <{SENDER}>',
        "subject": "[SciTeX-office] DONE: item 21",
        "unread": True,
        "ours": True,
        "auth": "spf=pass dkim=pass dmarc=pass",
        "verified": True,
    }


def test_other_mail_is_not_listed_by_default(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path)
    # Assert
    assert plan.others == []


def test_list_all_names_the_other_mail(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path, list_all=True)
    # Assert
    assert [m.uid for m in plan.others] == [3, 5, 6]


def test_list_all_never_lists_mail_naming_the_keeper(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path, list_all=True)
    # Assert
    assert 4 not in [m.uid for m in plan.ours + plan.others]


def test_apply_brings_our_notices_to_inbox(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert len(state.folders["INBOX"]) == 6 + 3


def test_apply_leaves_everything_else_in_junk(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert state.uids(JUNK) == [3, 4, 5, 6, 8]


def test_apply_with_list_all_still_moves_only_ours(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True, list_all=True)
    # Assert
    assert state.uids(JUNK) == [3, 4, 5, 6, 8]


def test_apply_keeps_unread_mail_unread(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert [m.flags for m in state.folders["INBOX"] if m.raw == ours(21)] == [set()]


def test_apply_keeps_read_mail_read(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert [
        m.flags for m in state.folders["INBOX"] if m.raw == ours(22, "affairs")
    ] == [{"\\Seen"}]


def test_apply_sends_no_mutating_command_but_uid_move(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert not [
        line
        for line in state.commands
        if any(f" {verb}" in line.upper() for verb in MUTATING)
    ]


def test_every_move_goes_to_inbox(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert {
        line.split(" MOVE ", 1)[1].split(" ", 1)[1]
        for line in state.commands
        if " MOVE " in line
    } == {'"INBOX"'}


def test_only_the_junk_folder_is_opened(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert {
        line.split(" SELECT ", 1)[1].strip('"')
        for line in state.commands
        if " SELECT " in line
    } == {JUNK}


def test_no_fetch_reads_a_body(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    rescue(imap_server, tmp_path, apply=True, list_all=True, why=True)
    # Assert
    assert not [
        line
        for line in state.commands
        if " FETCH " in line and ("BODY[" in line or "RFC822" in line)
    ]


def test_no_folder_is_created_or_removed(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    before = sorted(state.folders)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert sorted(state.folders) == before


def test_a_second_run_moves_nothing_more(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    rescue(imap_server, tmp_path, apply=True)
    # Act
    plan = rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert plan.moved == []


def test_why_reports_the_filter_headers_of_our_notice(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path, why=True)
    # Assert
    assert [
        [line for line in e["filter_headers"] if line["name"] == "X-Spam-Status"]
        for e in plan.why
        if e["uid"] == 7
    ] == [[{"name": "X-Spam-Status", "value": "Yes, score=7.1"}]]


def test_why_gives_other_headers_by_name_only(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path, why=True)
    # Assert
    assert "private" not in json.dumps(plan.why)


def test_why_never_fetches_mail_that_is_not_ours(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path, why=True, list_all=True)
    # Assert
    assert {e["uid"] for e in plan.why} <= {1, 2, 7, 8}


def test_rescue_wanted_sees_a_notice_that_was_in_junk(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path)
    # Assert
    assert rescue_wanted(plan, "<notice-21@example.org>") is True


def test_rescue_wanted_misses_a_notice_that_was_not_in_junk(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path)
    # Assert
    assert rescue_wanted(plan, "<absent@example.org>") is False


def test_a_server_without_move_is_refused(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2], capabilities=("IMAP4rev1", "UIDPLUS"))
    # Act
    message = refusal(imap_server, tmp_path, apply=True)
    # Assert
    assert "MOVE" in message


def test_without_move_nothing_is_copied_or_expunged(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state, capabilities=("IMAP4rev1", "UIDPLUS"))
    # Act
    refusal(imap_server, tmp_path, apply=True)
    # Assert
    assert (state.uids(JUNK), len(state.folders["INBOX"])) == (
        [1, 2, 3, 4, 5, 6, 7, 8],
        6,
    )


@pytest.mark.parametrize(
    "name",
    ["", "INBOX", "inbox", "No such folder", PARENT + "/office/x", "jun", "JUNK", "Junk"],
)
def test_a_junk_name_that_matches_no_folder_is_refused(imap_server, tmp_path, name):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    message = refusal(imap_server, tmp_path, junk=name)
    # Assert
    assert "junk folder" in message or "found 0" in message


def test_a_folder_merely_ending_in_the_name_is_not_taken(imap_server):
    # Arrange
    lines = [
        b'(\\HasNoChildren) "/" "junk"',
        b'(\\HasNoChildren) "/" "Archive/junk"',
    ]
    # Act
    found = find_junk_folder(lines, "junk")
    # Assert
    assert found == "junk"


def test_two_folders_differing_only_in_case_are_told_apart(imap_server):
    # Arrange
    lines = [
        b'(\\HasNoChildren) "/" "junk"',
        b'(\\HasNoChildren) "/" "Junk"',
    ]
    # Act
    found = [find_junk_folder(lines, name) for name in ("junk", "Junk")]
    # Assert
    assert found == ["junk", "Junk"]


def test_an_unguarded_client_is_refused(imap_server, tmp_path):
    # Arrange
    import imaplib

    host, port, state = imap_server
    seed_junk(state)
    client = imaplib.IMAP4(host, port)
    client.login(OWNER, "pw")
    # Act
    with pytest.raises(FilingRefused, match="guarded"):
        rescue_notices(client, junk=JUNK, sender=SENDER, owner=OWNER, authserv=AUTHSERV)
    # Assert
    client.logout()


def test_an_applied_rescue_needs_a_log_path(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    message = refusal(imap_server, tmp_path, apply=True, log_path=None)
    # Assert
    assert "log path" in message


def test_guard_is_closed_again_after_a_run(imap_server, tmp_path):
    # Arrange
    host, port, state = imap_server
    seed_junk(state)
    client = GuardedIMAP4(host, port)
    client.login(OWNER, "pw")
    # Act
    rescue_notices(
        client,
        junk=JUNK,
        authserv=AUTHSERV,
        sender=SENDER,
        owner=OWNER,
        apply=True,
        log_path=tmp_path / "logs" / "f.jsonl",
    )
    approved = client.archive_approved
    client.logout()
    # Assert
    assert approved is False


def test_the_log_records_each_moved_uid(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    records = [
        json.loads(line)
        for line in (tmp_path / "logs" / "filing.jsonl").read_text().splitlines()
    ]
    assert sorted(
        (r["action"], r["mailbox"], r["uid"], r["folder"])
        for r in records
        if r["status"] == "moved"
    ) == [("rescue-notice", JUNK, uid, "INBOX") for uid in (1, 2, 7)]


def test_the_log_holds_no_address_or_subject(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    rescue(imap_server, tmp_path, apply=True, list_all=True)
    # Assert
    text = (tmp_path / "logs" / "filing.jsonl").read_text()
    assert "@" not in text and "DONE" not in text


def test_the_log_is_owner_only(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    mode = stat.S_IMODE((tmp_path / "logs" / "filing.jsonl").stat().st_mode)
    assert mode == 0o600


def test_describe_summarises_the_run(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    lines = describe_rescue(rescue(imap_server, tmp_path))
    # Assert
    assert lines[1] == (
        "found: 8 | ours: 3 | ours-unauthenticated: 1 | others: 3 "
        "| protected address: 1 | would move (dry run): 3"
    )


def _only(state, raw):
    """Junk holding exactly one message."""
    seed(state)
    state.folders[JUNK] = []
    state.add(JUNK, Message(1, set(), raw, ARRIVED))


def test_an_unauthenticated_notice_is_listed_as_unverified(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path)
    # Assert
    assert [(m.uid, m.verified, m.auth) for m in plan.unverified] == [
        (8, False, "none")
    ]


def test_an_unauthenticated_notice_is_never_planned(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path, apply=True, list_all=True)
    # Assert
    assert 8 not in plan.to_move + plan.moved


@pytest.mark.parametrize("auth", UNPROVEN.values(), ids=UNPROVEN.keys())
def test_a_notice_the_server_does_not_vouch_for_stays_in_junk(
    imap_server, tmp_path, auth
):
    # Arrange
    state = imap_server[2]
    _only(state, ours(41, auth=auth))
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert state.uids(JUNK) == [1]


@pytest.mark.parametrize("auth", UNPROVEN.values(), ids=UNPROVEN.keys())
def test_a_notice_the_server_does_not_vouch_for_is_listed(imap_server, tmp_path, auth):
    # Arrange
    _only(imap_server[2], ours(41, auth=auth))
    # Act
    plan = rescue(imap_server, tmp_path)
    # Assert
    assert [m.uid for m in plan.unverified] == [1]


VOUCHED = {
    "smtp-auth": _SUBMISSION + _AR + f'auth=pass smtp.auth="{SENDER.upper()}"\r\n',
    "dkim-d": "Authentication-Results: mx.example.org; dkim=pass header.d=example.org\r\n",
    "dkim-i": "Authentication-Results: mx.example.org; dkim=pass header.i=@example.org\r\n",
    "dmarc": "Authentication-Results: mx.example.org; dmarc=pass header.from=example.org\r\n",
    "folded-subdomain": (
        "Authentication-Results: mx.example.org;\r\n dkim=pass (ok)\r\n"
        " header.d=mail.example.org\r\n"
    ),
}


@pytest.mark.parametrize("auth", VOUCHED.values(), ids=VOUCHED.keys())
def test_a_notice_the_server_vouches_for_is_moved(imap_server, tmp_path, auth):
    # Arrange
    state = imap_server[2]
    _only(state, ours(41, auth=auth))
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert state.uids(JUNK) == []


def test_a_forged_from_with_a_pass_for_its_own_domain_stays(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    forged = ours(41, auth=UNPROVEN["other-domain"])
    _only(state, forged)
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert state.folders[JUNK][0].raw == forged


def test_sender_verified_reads_only_the_topmost_header():
    # Arrange
    import email

    header = email.message_from_string(UNPROVEN["forged-second-header"] + "\r\n")
    # Act
    verified = sender_verified(header, SENDER, AUTHSERV)
    # Assert
    assert verified is False


def test_keeper_mail_with_a_pass_is_still_counted_only(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    _only(state, ours(41, extra="Cc: keeper@scitex.ai\r\n"))
    # Act
    plan = rescue(imap_server, tmp_path, apply=True, list_all=True, why=True)
    # Assert
    assert (plan.protected, plan.ours, plan.unverified, plan.others, plan.why) == (
        1,
        [],
        [],
        [],
        [],
    )


def test_keeper_mail_with_a_pass_stays_in_junk(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    _only(state, ours(41, extra="Cc: keeper@scitex.ai\r\n"))
    # Act
    rescue(imap_server, tmp_path, apply=True)
    # Assert
    assert state.uids(JUNK) == [1]


def test_describe_marks_the_unauthenticated_notice(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    lines = describe_rescue(rescue(imap_server, tmp_path))
    # Assert
    assert [
        line
        for line in lines
        if "UNAUTHENTICATED (not moved)" in line and "item 27" in line
    ]


RESERVED_PINS = [
    "INBOX",
    "Inbox",
    "inbox",
    " INBOX ",
    "Sent",
    "Sent ",
    "SENT",
    "Drafts",
    "drafts/Send Later",
    "Trash",
    "Archive",
    "archive/Etc",
    "INBOX/junk",
    "INBOX.junk",
    "Inbox / Junk",
    "",
    "   ",
    "/",
    PARENT,
    PARENT.upper(),
    "INBOX/" + PARENT,
    PARENT + "/office",
    "x/" + PARENT + " /office",
]


@pytest.mark.parametrize("name", RESERVED_PINS)
def test_a_reserved_name_is_never_a_junk_folder(name):
    # Arrange
    reserved = (PARENT,)
    # Act
    refused = is_reserved_folder(name, reserved)
    # Assert
    assert refused is True


@pytest.mark.parametrize("name", ["junk", "Junk", "spam", "Bulk Mail", "junk/old"])
def test_a_junk_name_is_not_reserved(name):
    # Arrange
    reserved = (PARENT,)
    # Act
    refused = is_reserved_folder(name, reserved)
    # Assert
    assert refused is False


@pytest.mark.parametrize("name", ["INBOX", "Inbox", "Sent ", "Trash", "Other "])
def test_a_reserved_pin_that_exists_is_refused_before_it_is_opened(
    imap_server, tmp_path, name
):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    state.folders["Sent"] = []
    state.folders["Inbox"] = []
    # Act
    refusal(imap_server, tmp_path, junk=name, apply=True, reserved=("Other",))
    # Assert
    assert not [
        line for line in state.commands if " SELECT " in line or " EXAMINE " in line
    ]


def test_a_reserved_pin_moves_nothing(imap_server, tmp_path):
    # Arrange
    state = imap_server[2]
    seed_junk(state)
    # Act
    refusal(imap_server, tmp_path, junk="Inbox", apply=True)
    # Assert
    assert (len(state.folders["INBOX"]), len(state.folders[JUNK])) == (6, 8)


def test_source_matching_stays_case_sensitive(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    message = refusal(imap_server, tmp_path, junk="JUNK")
    # Assert
    assert "found 0" in message


@pytest.mark.parametrize(
    "authserv", ["", "  ", "mx example", "mx.example.org;x", "a" * 256]
)
def test_a_run_without_a_usable_pin_is_refused(imap_server, tmp_path, authserv):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    message = refusal(imap_server, tmp_path, apply=True, authserv=authserv)
    # Assert
    assert "authserv-id" in message


def test_a_notice_vouched_for_by_another_server_is_not_moved(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path, apply=True, authserv="mx.example.com")
    # Assert
    assert plan.moved == []


def test_why_reports_the_received_trace_and_the_pin(imap_server, tmp_path):
    # Arrange
    seed_junk(imap_server[2])
    # Act
    plan = rescue(imap_server, tmp_path, why=True)
    # Assert
    assert {
        (e["authserv_id"], e["authserv_pinned"], tuple(sorted(e["received"])))
        for e in plan.why
    } <= {
        ("mx.example.org", True, ("authenticated", "by", "with")),
        ("", False, ("authenticated", "by", "with")),
    }


# EOF
