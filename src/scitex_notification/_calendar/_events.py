#!/usr/bin/env python3
# File: src/scitex_notification/_calendar/_events.py

"""Read the events of a time range (read-only): "is he free at 14:00?"."""

from __future__ import annotations

import datetime as _dt
from typing import Any, Mapping, Optional

from ._client import GoogleCalendarClient
from ._credentials import load_credentials
from ._milestone import summarize_calendar, verify_account
from ._rules import (
    CalendarError,
    CalendarInputError,
    event_time,
    parse_milestone_time,
)

READABLE = ("owner", "writer", "reader")


def parse_range(start: Any, end: Any) -> tuple[_dt.datetime, _dt.datetime]:
    """Both times as aware Asia/Tokyo datetimes; ``end`` must be later."""
    first, last = parse_milestone_time(start), parse_milestone_time(end)
    if last <= first:
        raise CalendarInputError(f"end {last} is not after start {first}")
    return first, last


def select_calendars(entries: list, name: Optional[str] = None) -> tuple[list, list]:
    """(readable entries, names of the entries that show no events).

    With ``name``, only calendars called exactly that; none raises.
    """
    chosen = [
        e
        for e in entries
        if name is None or name in (e.get("summaryOverride"), e.get("summary"))
    ]
    if not chosen:
        names = sorted(str(summarize_calendar(e)["name"]) for e in entries)
        raise CalendarError(f"no calendar named {name!r}; visible: {names}")
    readable = [e for e in chosen if e.get("accessRole") in READABLE]
    hidden = [summarize_calendar(e)["name"] for e in chosen if e not in readable]
    return readable, hidden


def summarize_event(event: Mapping[str, Any], calendar: str) -> dict:
    """What a schedule check needs; no description, guests or links.

    ``busy`` is False for an event marked Free and for one the account
    declined. ``title`` is None when the calendar hides it. ``meeting`` is the
    same for every copy of one meeting (one date of a repeating one) in all
    calendars and stays when it is moved or renamed. ``response`` is the
    account's answer to an invitation, None when there is none to give.
    """
    start, end = event.get("start") or {}, event.get("end") or {}
    all_day = "date" in start
    mine = [a for a in event.get("attendees") or [] if a.get("self")]
    response = mine[0].get("responseStatus") if mine else None
    declined = any(a.get("responseStatus") == "declined" for a in mine)
    date = event.get("originalStartTime") or {}
    if "dateTime" in date:
        date = event_time(date).isoformat()
    else:
        date = date.get("date", "")
    meeting = f"{event.get('iCalUID') or event.get('id')} {date}".strip()
    return {
        "calendar": calendar,
        "title": event.get("summary"),
        "start": start["date"] if all_day else event_time(start).isoformat(),
        "end": end["date"] if all_day else event_time(end).isoformat(),
        "all_day": all_day,
        "busy": event.get("transparency") != "transparent" and not declined,
        "meeting": meeting,
        "response": "declined" if declined else response,
        "event_type": event.get("eventType") or "default",
    }


def list_events(
    start: Any,
    end: Any,
    calendar: Optional[str] = None,
    *,
    client: Optional[GoogleCalendarClient] = None,
) -> dict:
    """Events overlapping [start, end) in every visible calendar, by start.

    ``searched`` names the calendars that were read. No event in the result
    means free only in those: a calendar that is not shared with the account
    does not appear at all.
    """
    first, last = parse_range(start, end)  # validate before any network
    client = client or GoogleCalendarClient(load_credentials())
    entries = client.calendar_list()
    verify_account(entries, client.credentials.account)
    readable, hidden = select_calendars(entries, calendar)
    events = []
    for entry in readable:
        name = summarize_calendar(entry)["name"]
        events += [
            summarize_event(e, name)
            for e in client.events_between(entry["id"], first, last)
            if e.get("status") != "cancelled"
        ]
    return {
        "account": client.credentials.account,
        "from": first.isoformat(),
        "to": last.isoformat(),
        "searched": [summarize_calendar(e)["name"] for e in readable],
        "not_readable": hidden,
        "events": sorted(events, key=lambda e: (e["start"], e["calendar"])),
    }


# EOF
