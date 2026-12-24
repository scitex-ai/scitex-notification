"""send_later_schedule: the Thunderbird Send Later add-on's draft headers.

The header values are the ones in the add-on's own tests
(Extended-Thunder/send-later, ``test/mimetests.js`` and
``test/headers_to_dom_element_tests.js``).
"""

from __future__ import annotations

import email
import email.policy

from scitex_notification._imap_drafts._send_later import send_later_schedule


def _headers(*lines: str):
    raw = "".join(line + "\r\n" for line in ("Subject: s", *lines)) + "\r\n"
    return email.message_from_bytes(raw.encode(), policy=email.policy.default)


def test_a_draft_without_the_header_is_not_scheduled():
    # Arrange
    headers = _headers()
    # Act
    schedule = send_later_schedule(headers)
    # Assert
    assert schedule is None


def test_the_send_time_is_returned_in_utc():
    # Arrange
    headers = _headers("X-Send-Later-At: Fri, 30 Oct 2020 18:28:18 -0700")
    # Act
    schedule = send_later_schedule(headers)
    # Assert
    assert schedule["at"] == "2020-10-31T01:28:18+00:00"


def test_a_one_off_message_has_no_recurrence():
    # Arrange
    headers = _headers(
        "X-Send-Later-At: Fri, 22 Jan 2021 15:31:00 -0800", "X-Send-Later-Recur: none"
    )
    # Act
    schedule = send_later_schedule(headers)
    # Assert
    assert schedule["recur"] == ""


def test_the_recurrence_spec_is_kept_as_written():
    # Arrange
    headers = _headers(
        "X-Send-Later-At: Fri, 22 Jan 2021 15:31:00 -0800",
        "X-Send-Later-Recur: monthly 6 2 / 2 until 2021-05-01T23:16:24.397Z",
    )
    # Act
    schedule = send_later_schedule(headers)
    # Assert
    assert schedule["recur"] == "monthly 6 2 / 2 until 2021-05-01T23:16:24.397Z"


def test_an_unparseable_send_time_keeps_the_draft_scheduled():
    # Arrange
    headers = _headers("X-Send-Later-At: foo")
    # Act
    schedule = send_later_schedule(headers)
    # Assert
    assert schedule == {"at": None, "recur": "", "raw": "foo"}


def test_a_send_time_without_a_zone_is_read_as_utc():
    # Arrange
    headers = _headers("X-Send-Later-At: Fri, 22 Jan 2021 15:31:00 -0000")
    # Act
    schedule = send_later_schedule(headers)
    # Assert
    assert schedule["at"] == "2021-01-22T15:31:00+00:00"


# EOF
