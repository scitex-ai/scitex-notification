#!/usr/bin/env python3
"""Read the schedule the Thunderbird "Send Later" add-on writes into a draft.

Send Later keeps a scheduled message in the Drafts folder and marks it with
headers (Extended-Thunder/send-later, ``background.js``):

* ``X-Send-Later-At``: the send time, RFC 5322 (``Mon, 7 Dec 2026 08:30:00 +0900``);
* ``X-Send-Later-Recur``: the recurrence spec (``daily``, ``weekly 1 / 2`` ...),
  present only on a recurring message;
* ``X-Send-Later-Uuid``: the Thunderbird profile that will send it.

Only ``X-Send-Later-At`` decides that a draft is scheduled.
"""

from __future__ import annotations

import datetime as dt
import email.utils

SEND_LATER_AT_HEADER = "X-Send-Later-At"
SEND_LATER_RECUR_HEADER = "X-Send-Later-Recur"


def send_later_schedule(headers) -> dict | None:
    """The Send Later schedule of a draft's headers, or ``None`` without one.

    Returns ``{"at", "recur", "raw"}``: ``at`` is the send time as an aware
    UTC ISO string, ``recur`` the recurrence spec or ``""``, ``raw`` the
    header as written. A send time that cannot be parsed keeps the draft
    marked as scheduled: ``at`` is ``None`` and ``raw`` holds the value.
    """
    value = headers.get(SEND_LATER_AT_HEADER)
    if value is None:
        return None
    raw = " ".join(str(value).split())
    try:
        at = email.utils.parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        at = None
    if at is not None:
        if at.tzinfo is None:  # "-0000": UTC, zone not stated
            at = at.replace(tzinfo=dt.timezone.utc)
        at = at.astimezone(dt.timezone.utc).isoformat()
    recur = " ".join(str(headers.get(SEND_LATER_RECUR_HEADER, "")).split())
    return {"at": at, "recur": "" if recur == "none" else recur, "raw": raw}


# EOF
