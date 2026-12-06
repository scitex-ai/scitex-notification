#!/usr/bin/env python3
"""The junk-rescue gate: which headers make a notice 'vouched for'.

Each case is a header block as a receiving server would deliver it, read by
the real functions; nothing is patched.
"""

from __future__ import annotations

import email

import pytest

from scitex_notification._notice_filing._rescue_auth import (
    authserv_id,
    received_submission,
    received_trace,
    sender_verified,
)

SENDER = "agent@example.org"
PIN = "mx.example.org"
AR = "Authentication-Results: mx.example.org; "
LOGIN = f"auth=pass smtp.auth={SENDER} smtp.mailfrom={SENDER}\r\n"
HOP = (
    "Received: from client.example.net (client.example.net [192.0.2.7])\r\n"
    "\t(Authenticated sender: someone)\r\n"
    "\tby mx.example.org (Postfix) with ESMTPSA id 4ABC;\r\n"
    "\tSat, 6 Dec 2026 00:00:00 +0000 (UTC)\r\n"
)
RELAY = HOP.replace("ESMTPSA", "ESMTPS")
DKIM = "dkim=pass header.d=example.org\r\n"


def read(block: str):
    return email.message_from_string(block + "\r\n")


def verified(block: str, authserv: str = PIN) -> bool:
    return sender_verified(read(block), SENDER, authserv)


# -- bound 1: the pin is mandatory and exact -------------------------------

PIN_MISSES = {
    "other-server": "Authentication-Results: mx.example.com; " + DKIM,
    "subdomain-of-pin": "Authentication-Results: a.mx.example.org; " + DKIM,
    "pin-as-suffix": "Authentication-Results: evilmx.example.org; " + DKIM,
    "pin-in-a-comment": "Authentication-Results: other.example (mx.example.org); "
    + DKIM,
    "no-authserv-id": "Authentication-Results: dkim=pass header.d=example.org\r\n",
    "no-header": "",
    "pin-only-on-the-second-header": (
        "Authentication-Results: other.example; none\r\n" + AR + DKIM
    ),
    "login-under-another-server": HOP
    + "Authentication-Results: mx.example.com; "
    + LOGIN,
}


@pytest.mark.parametrize("block", PIN_MISSES.values(), ids=PIN_MISSES.keys())
def test_another_authserv_id_is_never_verified(block):
    # Arrange
    header = read(block)
    # Act
    result = sender_verified(header, SENDER, PIN)
    # Assert
    assert result is False


@pytest.mark.parametrize("authserv", ["", "   ", None])
def test_no_pin_verifies_nothing(authserv):
    # Arrange
    header = read(HOP + AR + LOGIN)
    # Act
    result = sender_verified(header, SENDER, authserv)
    # Assert
    assert result is False


def test_no_pin_and_no_header_is_not_a_match():
    # Arrange
    header = read("Subject: x\r\n")
    # Act
    result = sender_verified(header, SENDER, "")
    # Assert
    assert result is False


@pytest.mark.parametrize(
    "authserv", ["mx.example.org", "MX.Example.ORG", " mx.example.org "]
)
def test_the_pin_matches_whatever_its_letter_case(authserv):
    # Arrange
    header = read(AR + DKIM)
    # Act
    result = sender_verified(header, SENDER, authserv)
    # Assert
    assert result is True


def test_authserv_id_reads_the_topmost_header():
    # Arrange
    header = read("Authentication-Results: MX.Example.org 1; none\r\n" + AR + DKIM)
    # Act
    found = authserv_id(header)
    # Assert
    assert found == "mx.example.org"


FAILS = {
    "dkim-fail-beside-login": HOP + AR + LOGIN.strip() + "; dkim=fail\r\n",
    "auth-fail": HOP + AR + f"auth=fail smtp.auth={SENDER}\r\n",
    "spf-softfail-beside-dkim-pass": AR + "spf=softfail; " + DKIM,
    "dkim-permfail-beside-dmarc-pass": AR
    + "dkim=permfail; dmarc=pass header.from=example.org\r\n",
    "dmarc-fail-after-login": HOP + AR + LOGIN.strip() + "; dmarc=fail\r\n",
    "fail-behind-a-comment": AR + "dkim=pass header.d=example.org; (x) spf=fail\r\n",
    "fail-in-upper-case": AR + "DKIM=FAIL; dmarc=pass header.from=example.org\r\n",
}


@pytest.mark.parametrize("block", FAILS.values(), ids=FAILS.keys())
def test_a_fail_anywhere_in_the_header_disqualifies(block):
    # Arrange
    header = read(block)
    # Act
    result = sender_verified(header, SENDER, PIN)
    # Assert
    assert result is False


# -- bound 2: auth=pass AND smtp.auth == the sender, exactly ---------------

NOT_A_LOGIN = {
    "auth-pass-alone": HOP + AR + "auth=pass\r\n",
    "auth-pass-with-mailfrom-only": HOP + AR + f"auth=pass smtp.mailfrom={SENDER}\r\n",
    "smtp-auth-without-auth-pass": HOP + AR + f"smtp.auth={SENDER}\r\n",
    "auth-none": HOP + AR + f"auth=none smtp.auth={SENDER}\r\n",
    "auth-temperror": HOP + AR + f"auth=temperror smtp.auth={SENDER}\r\n",
    "another-account": HOP + AR + "auth=pass smtp.auth=other@example.org\r\n",
    "another-domain": HOP + AR + "auth=pass smtp.auth=agent@example.com\r\n",
    "local-part-only": HOP + AR + "auth=pass smtp.auth=agent\r\n",
    "sender-as-prefix": HOP + AR + f"auth=pass smtp.auth={SENDER}.evil.example\r\n",
    "sender-as-suffix": HOP + AR + f"auth=pass smtp.auth=x{SENDER}\r\n",
    "empty-quoted": HOP + AR + 'auth=pass smtp.auth=""\r\n',
    "two-logins-one-of-them-ours": HOP
    + AR
    + f"auth=pass smtp.auth=other@example.org smtp.auth={SENDER}\r\n",
    "our-login-in-another-clause": HOP
    + AR
    + f"auth=pass smtp.auth=other@example.org; x=pass smtp.auth={SENDER}\r\n",
    "pass-and-login-in-different-clauses": HOP
    + AR
    + f"auth=pass; spf=pass smtp.auth={SENDER}\r\n",
    "login-only-in-a-comment": HOP + AR + f"auth=pass (smtp.auth={SENDER})\r\n",
    "pass-clause-names-the-login-only-in-a-comment": HOP
    + AR
    + f"auth=pass (smtp.auth={SENDER}); spf=pass smtp.auth={SENDER}\r\n",
    "not-the-smtp-ptype": HOP + AR + f"auth=pass xsmtp.auth={SENDER}\r\n",
    "spf-pass-only": AR + "spf=pass smtp.mailfrom=example.org\r\n",
}


@pytest.mark.parametrize("block", NOT_A_LOGIN.values(), ids=NOT_A_LOGIN.keys())
def test_only_the_senders_own_login_counts(block):
    # Arrange
    header = read(block)
    # Act
    result = sender_verified(header, SENDER, PIN)
    # Assert
    assert result is False


LOGINS = {
    "plain": HOP + AR + LOGIN,
    "quoted": HOP + AR + f'auth=pass smtp.auth="{SENDER}"\r\n',
    "upper-case": HOP + AR + f"auth=pass smtp.auth={SENDER.upper()}\r\n",
    "spaces-around-equals": HOP + AR + f"auth = pass smtp.auth = {SENDER}\r\n",
    "folded": HOP + AR + f"auth=pass\r\n\tsmtp.auth={SENDER}\r\n",
    "esmtpa": HOP.replace("ESMTPSA", "ESMTPA") + AR + LOGIN,
    "authserv-version": HOP + "Authentication-Results: mx.example.org 1; " + LOGIN,
}


@pytest.mark.parametrize("block", LOGINS.values(), ids=LOGINS.keys())
def test_the_senders_own_login_is_verified(block):
    # Arrange
    header = read(block)
    # Act
    result = sender_verified(header, SENDER, PIN)
    # Assert
    assert result is True


# -- bound 3: the topmost Received must be the pinned server's own
#    authenticated hop, which a sender outside cannot write ---------------

NOT_SUBMITTED = {
    "no-received": AR + LOGIN,
    "ordinary-inbound-hop": RELAY + AR + LOGIN,
    "plain-esmtp": HOP.replace("ESMTPSA", "ESMTP") + AR + LOGIN,
    "authenticated-hop-of-another-server": HOP.replace(
        "by mx.example.org", "by mx.example.com"
    )
    + AR
    + LOGIN,
    "authenticated-hop-below-an-inbound-one": RELAY + HOP + AR + LOGIN,
    "authenticated-only-in-a-comment": (
        "Received: from a.example (with ESMTPSA) by mx.example.org with ESMTPS;"
        " Sat, 6 Dec 2026 00:00:00 +0000\r\n" + AR + LOGIN
    ),
    "protocol-after-the-date": (
        "Received: by mx.example.org with ESMTP; with ESMTPSA\r\n" + AR + LOGIN
    ),
    "forged-header-below-the-servers-own": (RELAY + AR + "none\r\n" + HOP + AR + LOGIN),
}


@pytest.mark.parametrize("block", NOT_SUBMITTED.values(), ids=NOT_SUBMITTED.keys())
def test_a_login_without_the_servers_authenticated_hop_is_not_verified(block):
    # Arrange
    header = read(block)
    # Act
    result = sender_verified(header, SENDER, PIN)
    # Assert
    assert result is False


def test_received_submission_needs_the_pinned_server():
    # Arrange
    header = read(HOP)
    # Act
    result = received_submission(header, "mx.example.com")
    # Assert
    assert result is False


def test_received_trace_names_server_and_protocol():
    # Arrange
    header = read(HOP)
    # Act
    trace = received_trace(header)
    # Assert
    assert trace == {"by": "mx.example.org", "with": "esmtpsa", "authenticated": True}


def test_received_trace_of_an_inbound_hop_is_not_authenticated():
    # Arrange
    header = read(RELAY)
    # Act
    trace = received_trace(header)
    # Assert
    assert trace == {"by": "mx.example.org", "with": "esmtps", "authenticated": False}


def test_received_trace_keeps_no_client_address():
    # Arrange
    header = read(HOP)
    # Act
    trace = received_trace(header)
    # Assert
    assert "192.0.2.7" not in repr(trace)


def test_received_trace_without_a_received_header_is_empty():
    # Arrange
    header = read("Subject: x\r\n")
    # Act
    trace = received_trace(header)
    # Assert
    assert trace == {"by": "", "with": "", "authenticated": False}


# -- the dkim / dmarc path is unchanged under the pin ----------------------

ALIGNED = {
    "dkim-d": AR + DKIM,
    "dkim-i": AR + "dkim=pass header.i=@example.org\r\n",
    "dkim-subdomain": AR + "dkim=pass header.d=mail.example.org\r\n",
    "dmarc": AR + "dmarc=pass header.from=example.org\r\n",
    "dkim-on-an-inbound-hop": RELAY + AR + DKIM,
    "dkim-beside-another-login": HOP
    + AR
    + "auth=pass smtp.auth=other@example.org; "
    + DKIM,
}


@pytest.mark.parametrize("block", ALIGNED.values(), ids=ALIGNED.keys())
def test_an_aligned_dkim_or_dmarc_pass_is_still_verified(block):
    # Arrange
    header = read(block)
    # Act
    result = sender_verified(header, SENDER, PIN)
    # Assert
    assert result is True


def test_a_dkim_pass_for_another_domain_is_not_verified():
    # Arrange
    header = read(AR + "dkim=pass header.d=example.com\r\n")
    # Act
    result = sender_verified(header, SENDER, PIN)
    # Assert
    assert result is False


# EOF
