"""Notices that were read, a day later: what moves, and what stays in INBOX."""

from __future__ import annotations

import dataclasses

import pytest

from .conftest import ARRIVED, CONFIG, PARENT, Message, notice, run, seed

CALM = dataclasses.replace(
    CONFIG,
    agents={},
    default_folder="/",
    backlog_days=0,
    only_seen=True,
    keep_open_questions=True,
)
PLUS = "agent+cc-kkj@example.org"


def inbox(server, *messages):
    seed(server[2])
    server[2].folders["INBOX"] = []
    for uid, raw, flags in messages:
        server[2].add("INBOX", Message(uid, set(flags), raw, ARRIVED))


def planned(plan):
    return [n.uid for n in plan.to_move]


def test_a_read_notice_goes_into_the_parent_itself(imap_server, tmp_path):
    # Arrange
    inbox(imap_server, (1, notice(1), ("\\Seen",)), (2, notice(2), ()))
    # Act
    run(imap_server, tmp_path, config=CALM, apply=True)
    # Assert
    state = imap_server[2]
    assert (state.uids("INBOX"), len(state.folders[PARENT])) == ([2], 1)


def test_the_plus_address_of_an_agent_is_a_notice_too(imap_server, tmp_path):
    # Arrange
    inbox(imap_server, (1, notice(1, "cc-kkj", sender=PLUS), ("\\Seen",)))
    # Act
    plan = run(imap_server, tmp_path, config=CALM)
    # Assert
    assert planned(plan) == [1]


@pytest.mark.parametrize(
    "sender",
    ["agent@evil.org", "agentx@example.org", "x+agent@example.org", "a@example.org"],
)
def test_other_addresses_are_never_notices(imap_server, tmp_path, sender):
    # Arrange
    inbox(imap_server, (1, notice(1, "cc-kkj", sender=sender), ("\\Seen",)))
    # Act
    plan = run(imap_server, tmp_path, config=CALM)
    # Assert
    assert planned(plan) == []


def test_a_new_notice_waits(imap_server, tmp_path):
    # Arrange: arrived one hour before NOW
    inbox(imap_server, (1, notice(1), ("\\Seen",)))
    config = dataclasses.replace(CALM, min_age_hours=20)
    # Act
    plan = run(imap_server, tmp_path, config=config)
    # Assert
    assert plan.skipped == {"too-new": [1]}


@pytest.mark.parametrize(
    ("subject", "flags", "moves"),
    [
        ("NEEDS-YOU: which one?", ("\\Seen",), []),
        ("AWAITING-OPERATOR: a photo", ("\\Seen",), []),
        ("NEEDS-YOU: which one?", ("\\Seen", "\\Answered"), [1]),
        ("DONE: finished", ("\\Seen",), [1]),
        ("DONE: finished", ("\\Seen", "\\Flagged"), []),
    ],
)
def test_open_questions_stay_in_inbox(imap_server, tmp_path, subject, flags, moves):
    # Arrange
    inbox(imap_server, (1, notice(1, subject=subject), flags))
    # Act
    plan = run(imap_server, tmp_path, config=CALM)
    # Assert
    assert planned(plan) == moves


# EOF
