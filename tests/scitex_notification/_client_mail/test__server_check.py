"""Counting the results a server wrote, over headers like the ones it writes."""

import pytest

from scitex_notification._client_mail import count_server_results
from scitex_notification._client_mail._server_check import GROUPS

SERVER = "mail.example.org"
INNER = f"Received: from {SERVER} by store.example.org with LMTP id a; x\r\n"
FILTER = (
    f"Received: from {SERVER} (localhost [127.0.0.1]) by {SERVER} with ESMTP; x\r\n"
)
ENTRY = f"Received: from mx.client.example.com (x [192.0.2.1])\r\n\tby {SERVER} with ESMTPS; x\r\n"
LOGIN = f"Received: from localhost (x [192.0.2.2]) by {SERVER} with ESMTPSA; x\r\n"
OWN = f"Authentication-Results: {SERVER}; dkim=none;\r\n\tspf=pass smtp.mailfrom=a; dmarc=none\r\n"
NOTHING = f"Authentication-Results: {SERVER}; dkim=none; spf=none; dmarc=fail\r\n"
OTHER = "Authentication-Results: mx.list.example.com; spf=pass\r\n"
BOUNCE = f"Received: by {SERVER} (Postfix) id 4Xy; x\r\n"
GATE = f"Received: from gate (gate7.provider.example [192.0.2.3]) by {SERVER} with ESMTP; x\r\n"
CLAIM = f"Received: from gate7.provider.example (x.example.net [192.0.2.4]) by {SERVER} with ESMTP; x\r\n"
OWN_HOSTS = ("provider.example",)
SPF = "Received-SPF: pass\r\n"
HOP = "Received: from desk by mx.client.example.com with ESMTP; x\r\n"
REST = "From: contact@client.example.com\r\nSubject: private words\r\n\r\n"

CASES = {
    "own result": (INNER + FILTER + ENTRY + OWN + HOP + REST, "result_below_entry_hop"),
    "field between": (ENTRY + SPF + OWN + REST, "result_below_entry_hop"),
    "no result": (INNER + FILTER + ENTRY + HOP + REST, "outside_without_result"),
    "only another server": (ENTRY + OTHER + REST, "outside_without_result"),
    "result on top": (OWN + ENTRY + REST, "result_above_entry_hop"),
    "brought along": (ENTRY + HOP + OWN + REST, "result_further_down"),
    "two": (ENTRY + OWN + OWN + REST, "outside_with_two_results_under_its_name"),
    "list": (ENTRY + OWN + OTHER + REST, "outside_with_result_of_another_server"),
    "spf passes": (ENTRY + OWN + REST, "spf_pass"),
    "dmarc fails": (ENTRY + NOTHING + REST, "dmarc_not_pass"),
    "nothing passes": (ENTRY + NOTHING + REST, "outside_nothing_passes"),
    "logged in": (INNER + LOGIN + OWN + REST, "inside"),
    "taken by another server": (HOP + REST, "unclear"),
    "bounce": (INNER + BOUNCE + REST, "made_by_server"),
    "provider": (INNER + GATE + REST, "from_own_host"),
    "greets as provider": (INNER + CLAIM + REST, "outside_without_result"),
    "no way at all": (REST, "unclear"),
}


@pytest.mark.parametrize("header,word", CASES.values(), ids=CASES.keys())
def test_each_kind_of_mail_is_counted(header, word):
    # Arrange
    headers = [header.encode()]
    # Act
    counts = count_server_results(headers, SERVER, OWN_HOSTS)
    # Assert
    assert counts[word] == 1


def test_a_greeting_with_the_servers_name_is_outside():
    # Arrange
    greeting = f"Received: from {SERVER} (x [192.0.2.9]) by {SERVER} with ESMTP; x\r\n"
    # Act
    counts = count_server_results([(greeting + REST).encode()], SERVER)
    # Assert
    assert counts["outside_without_result"] == 1


def test_missing_results_are_shown_as_zero():
    # Arrange
    headers = [(ENTRY + OWN + REST).encode()] * 3
    # Act
    counts = count_server_results(headers, SERVER, OWN_HOSTS)
    # Assert
    assert (counts["outside"], counts["outside_without_result"]) == (3, 0)


def test_every_mail_is_outside_inside_or_unclear():
    # Arrange
    headers = [header.encode() for header, _ in CASES.values()]
    # Act
    counts = count_server_results(headers, SERVER, OWN_HOSTS)
    # Assert
    assert counts["mails"] == sum(counts[k] for k in GROUPS)


def test_nothing_of_a_mail_is_in_the_answer():
    # Arrange
    headers = [(ENTRY + OWN + OTHER + HOP + REST).encode()]
    # Act
    shown = str(count_server_results(headers, SERVER, OWN_HOSTS))
    # Assert
    assert not any(part in shown for part in ("example", "private", "192.0"))


# EOF
