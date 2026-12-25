"""Only the pinned server's own topmost verdict counts."""

from __future__ import annotations

import time

import pytest

from scitex_notification._client_mail import MailServer, read_auth
from scitex_notification._client_mail._headers import read_fields

SERVER = "mail.example.org"
PINNED = MailServer(SERVER, "below")
SENDER = "contact@client.example.com"
HOP = f"Received: from out.example.net by {SERVER} with ESMTPS id 1; date\r\n"


def verdict(value: str, before: str = HOP):
    raw = f"{before}Authentication-Results: {value}\r\nFrom: {SENDER}\r\n\r\n"
    return read_auth(read_fields(raw.encode()), SENDER, PINNED, "example.org")


@pytest.mark.parametrize(
    "value",
    [
        f"{SERVER}; dmarc=pass header.from=client.example.com",
        f"{SERVER}; dmarc=pass (p=NONE) header.from=client.example.com; spf=fail",
        f"{SERVER}; dkim=pass header.d=client.example.com",
        f"{SERVER}; dkim=pass header.i=@x.example header.d=mail.client.example.com",
        f"{SERVER}; dkim=fail header.d=x.example; dkim=pass header.d=client.example.com",
    ],
)
def test_dmarc_or_aligned_dkim_vouches_for_the_sender(value):
    # Arrange
    # Act
    result = verdict(value)
    # Assert
    assert result.verified


@pytest.mark.parametrize(
    "value",
    [
        "none",
        f"{SERVER}; none",
        f"{SERVER}; spf=pass smtp.mailfrom=client.example.com",
        f"{SERVER}; dkim=pass header.d=attacker.example",
        f"{SERVER}; dkim=pass header.d=example.com",
        f"{SERVER}; dkim=pass header.d=client.example.com.attacker.example",
        f"{SERVER}; dkim=pass",
        f"{SERVER}; dmarc=pass header.from=attacker.example",
        f"{SERVER}; dmarc=fail header.from=client.example.com;"
        " dkim=pass header.d=client.example.com",
        "other.example; dmarc=pass header.from=client.example.com",
        f"{SERVER}.attacker.example; dmarc=pass header.from=client.example.com",
        # text the sender chose, inside a quoted string or a comment
        f'{SERVER}; spf=pass smtp.mailfrom="a; dmarc=pass header.from=client.example.com b"',
        f"{SERVER}; spf=pass (x; dmarc=pass header.from=client.example.com)",
        f"{SERVER}; dkim=pass header.d=attacker.example header.d=client.example.com",
        f"{SERVER}; dmarc=pass header.from=client.example.com (open",
    ],
)
def test_anything_else_does_not(value):
    # Arrange
    # Act
    result = verdict(value)
    # Assert
    assert not result.verified


def test_a_result_below_a_foreign_hop_does_not_count():
    # Arrange
    foreign = "Received: from a.example by relay.example with SMTP; date\r\n"
    # Act
    result = verdict(
        f"{SERVER}; dmarc=pass header.from=client.example.com", HOP + foreign
    )
    # Assert
    assert not result.verified


def test_hand_overs_inside_the_own_server_are_accepted():
    # Arrange
    inside = f"Received: from {SERVER} by store.example.org with LMTP; date\r\n"
    # Act
    result = verdict(
        f"{SERVER}; dmarc=pass header.from=client.example.com", inside + HOP
    )
    # Assert
    assert result.verified


def test_a_second_result_further_down_is_ignored():
    # Arrange
    forged = (
        f"Authentication-Results: {SERVER}; dmarc=pass header.from=client.example.com"
    )
    # Act
    result = verdict(f"{SERVER}; dmarc=none\r\n{forged}")
    # Assert
    assert not result.verified


def test_the_summary_has_the_three_verdicts():
    # Arrange
    value = f"{SERVER}; spf=softfail; dkim=pass header.d=client.example.com"
    # Act
    result = verdict(value)
    # Assert
    assert result.summary == "spf=softfail dkim=pass dmarc=none"


def judge(raw: str, sender=SENDER, server=PINNED):
    return read_auth(read_fields(raw.encode()), sender, server, "example.org")


PASS = "dmarc=pass header.from=client.example.com"


@pytest.mark.parametrize(
    "raw",
    [
        # no Received line of the own server above the result
        f"Authentication-Results: {SERVER}; {PASS}\r\n",
        # an inner hop forged below a genuine one whose client said our name
        f"Received: from {SERVER} (a.example [203.0.113.9]) by {SERVER} with ESMTP; d\r\n"
        f"{HOP}Authentication-Results: {SERVER}; {PASS}\r\n",
        # the server's name in another spelling than its own
        f'{HOP}Authentication-Results: "{SERVER}"; {PASS}\r\n',
        f"{HOP}Authentication-Results: (x) {SERVER}; {PASS}\r\n",
        # a field hidden behind a bare CR
        f"{HOP}To: a\rAuthentication-Results: {SERVER}; {PASS}\r\n",
        # DKIM that does not name the signing domain
        f"{HOP}Authentication-Results: {SERVER}; dkim=pass header.i=@client.example.com\r\n",
    ],
)
def test_a_result_that_is_not_plainly_the_own_servers_is_refused(raw):
    # Arrange
    # Act
    result = judge(raw + "\r\n")
    # Assert
    assert not result.verified


@pytest.mark.parametrize("sender", ["boss@example.org", "boss@sub.example.org"])
def test_mail_that_claims_the_own_domain_is_never_confirmed(sender):
    # Arrange
    domain = sender.partition("@")[2]
    raw = f"{HOP}Authentication-Results: {SERVER}; dmarc=pass header.from={domain}\r\n"
    # Act
    result = judge(raw + "\r\n", sender)
    # Assert
    assert not result.verified


@pytest.mark.parametrize(
    "inside",
    [
        f"from {SERVER} (localhost [127.0.0.1]) by {SERVER} with ESMTP",
        f"from {SERVER} ({SERVER} [203.0.113.5]) by store.example.org with LMTP",
        f"from {SERVER} (unknown [10.0.0.4]) by store.example.org with LMTP",
    ],
)
def test_a_real_hand_over_inside_the_own_server_is_accepted(inside):
    # Arrange
    raw = f"Received: {inside}; d\r\n{HOP}Authentication-Results: {SERVER}; {PASS}\r\n"
    # Act
    result = judge(raw + "\r\n")
    # Assert
    assert result.verified


def test_filter_and_delivery_hops_of_the_own_server_may_stand_above():
    # Arrange
    raw = (
        f"Received: from {SERVER} by store.example with LMTP id a; date\r\n"
        f"Received: from {SERVER} (localhost [127.0.0.1])\r\n"
        f"\tby {SERVER} (Postfix) with ESMTP id b; date\r\n"
        f"Received: from out.example.net (out.example.net [192.0.2.1])\r\n"
        f"\tby {SERVER} (Postfix) with ESMTPS id c; date\r\n"
        f"Authentication-Results: {SERVER}; {PASS}\r\n\r\n"
    )
    # Act
    result = judge(raw)
    # Assert
    assert result.verified


def test_a_very_long_received_line_is_done_in_time():
    # Arrange
    raw = f"Received: from {'a' * 30_000}{' ' * 60_000}x\r\n"
    raw += f"Authentication-Results: {SERVER}; {PASS}\r\n\r\n"
    start = time.monotonic()
    # Act
    judge(raw)
    # Assert
    assert time.monotonic() - start < 2


ABOVE = MailServer(SERVER, "above")
INSIDE = f"Received: from {SERVER} (localhost [127.0.0.1]) by {SERVER} with ESMTP; d\r\n"
GOOD = f"Authentication-Results: {SERVER}; {PASS}\r\n"
BAD = f"Authentication-Results: {SERVER}; dmarc=fail header.from=client.example.com\r\n"


@pytest.mark.parametrize("raw", [INSIDE + GOOD + HOP, GOOD + HOP, INSIDE * 2 + GOOD + HOP])
def test_a_result_above_the_entry_line_counts_for_such_a_server(raw):
    # Arrange
    # Act
    result = judge(raw + "\r\n", server=ABOVE)
    # Assert
    assert result.verified


@pytest.mark.parametrize(
    "raw",
    [
        # the server wrote none; the sender brought one under its name
        INSIDE + HOP + GOOD,
        HOP + GOOD,
        # with forged hand-overs that look like the server's own
        INSIDE + HOP + INSIDE + GOOD + HOP,
        # the server says fail, the forged one below it says pass
        INSIDE + BAD + HOP + GOOD,
        # a client that greets with the server's name is outside
        f"Received: from {SERVER} (a.example [203.0.113.9]) by {SERVER} with ESMTP; d\r\n"
        + GOOD
        + HOP,
        # no entry line at all
        INSIDE + GOOD,
    ],
)
def test_what_a_sender_brings_never_counts_for_such_a_server(raw):
    # Arrange
    # Act
    result = judge(raw + "\r\n", server=ABOVE)
    # Assert
    assert not result.verified


def test_a_result_above_does_not_count_for_a_server_that_writes_below():
    # Arrange
    raw = INSIDE + GOOD + HOP + "\r\n"
    # Act
    result = judge(raw)
    # Assert
    assert not result.verified


@pytest.mark.parametrize("name,place", [("", "above"), (SERVER, ""), (SERVER, "top")])
def test_a_server_without_a_name_or_place_is_refused(name, place):
    # Arrange
    # Act
    # Assert
    with pytest.raises(ValueError):
        MailServer(name, place)


# EOF
