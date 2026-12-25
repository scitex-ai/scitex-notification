"""Only the pinned server's own topmost verdict counts."""

from __future__ import annotations

import pytest

from scitex_notification._client_mail import read_auth
from scitex_notification._client_mail._headers import read_fields

SERVER = "mail.example.org"
SENDER = "contact@client.example.com"
HOP = f"Received: from out.example.net by {SERVER} with ESMTPS id 1; date\r\n"


def verdict(value: str, before: str = HOP):
    raw = f"{before}Authentication-Results: {value}\r\nFrom: {SENDER}\r\n\r\n"
    return read_auth(read_fields(raw.encode()), SENDER, SERVER)


@pytest.mark.parametrize(
    "value",
    [
        f"{SERVER}; dmarc=pass header.from=client.example.com",
        f"{SERVER}; dmarc=pass (p=NONE) header.from=client.example.com; spf=fail",
        f"{SERVER}; dkim=pass header.d=client.example.com",
        f"{SERVER}; dkim=pass header.i=@mail.client.example.com header.s=s1",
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


# EOF
