#!/usr/bin/env python3
# File: src/scitex_notification/_calendar/_milestone.py

"""Account check, calendar resolution, and the verified milestone write."""

from __future__ import annotations

import datetime as _dt
import uuid
from typing import Any, Mapping, Optional

from ._client import GoogleCalendarClient
from ._credentials import load_credentials
from ._rules import (
    CalendarError,
    CalendarInputError,
    build_milestone_event,
    check_title,
    event_time,
    find_duplicate_milestones,
    parse_milestone_time,
    verify_milestone_event,
)

#: A private property of every milestone written here; its value is the id of
#: the event, so a copy made by hand does not pass for one.
MARK = "scitexNotificationMilestone"


def has_mark(event: Mapping[str, Any]) -> bool:
    """Whether this package wrote ``event`` itself (not a person, not a copy)."""
    private = (event.get("extendedProperties") or {}).get("private") or {}
    return bool(event.get("id")) and private.get(MARK) == event["id"]


def verify_account(entries: list, account: str) -> None:
    """Raise unless the primary calendar (== the signed-in account) is ``account``."""
    primary = [e for e in entries if e.get("primary")]
    owner = primary[0].get("id", "") if primary else ""
    if owner.lower() != account.lower():
        raise CalendarError(
            f"the credential belongs to {owner or 'an unknown account'!r}, "
            f"not {account!r}; re-run `scitex-notification calendar authorize` "
            f"signed in as {account}"
        )


def summarize_calendar(entry: Mapping[str, Any]) -> dict:
    return {
        "name": entry.get("summaryOverride") or entry.get("summary"),
        "id": entry.get("id"),
        "access_role": entry.get("accessRole"),
        "background_color": entry.get("backgroundColor"),
        "primary": bool(entry.get("primary")),
        "description": entry.get("description") or "",
    }


def resolve_calendar(entries: list, name: str) -> dict:
    """The one writable calendar called exactly ``name``."""
    matches = [
        e for e in entries if name in (e.get("summaryOverride"), e.get("summary"))
    ]
    if not matches:
        names = sorted(str(summarize_calendar(e)["name"]) for e in entries)
        raise CalendarError(f"no calendar named {name!r}; visible: {names}")
    if len(matches) > 1:
        raise CalendarError(f"{len(matches)} calendars are named {name!r}; ambiguous")
    entry = matches[0]
    if entry.get("accessRole") not in ("owner", "writer"):
        raise CalendarError(
            f"calendar {name!r} is {entry.get('accessRole')!r} for this account; "
            "it needs write access"
        )
    return entry


def list_calendars(client: Optional[GoogleCalendarClient] = None) -> dict:
    """Account-verified list of the calendars the configured account sees."""
    client = client or GoogleCalendarClient(load_credentials())
    entries = client.calendar_list()
    verify_account(entries, client.credentials.account)
    return {
        "account": client.credentials.account,
        "calendars": [summarize_calendar(e) for e in entries],
    }


def add_milestone(
    calendar: str,
    title: str,
    at: Any,
    note: Optional[str] = None,
    *,
    dry_run: bool = False,
    color_id: Optional[str] = None,
    client: Optional[GoogleCalendarClient] = None,
) -> dict:
    """Record one milestone; return what happened.

    ``status`` is ``created`` (written, read back and verified), ``exists``
    (an entry with this title at this second is already there; nothing
    written) or ``dry_run`` (every check done read-only; ``would_create``
    is True). Any failed check raises :class:`CalendarError`. ``color_id``
    sets an event colour; without it the calendar's own colour shows.
    """
    when = parse_milestone_time(at)
    build_milestone_event(title, when, note)  # validate before any network
    client = client or GoogleCalendarClient(load_credentials())
    entries = client.calendar_list()
    verify_account(entries, client.credentials.account)
    entry = resolve_calendar(entries, calendar)
    event = build_milestone_event(title, when, note, color_id=color_id)
    result = {
        "account": client.credentials.account,
        "calendar": summarize_calendar(entry)["name"],
        "calendar_id": entry["id"],
        "title": event["summary"],
        "at": when.isoformat(),
        "color_id": color_id,
    }
    window = _dt.timedelta(seconds=1)
    nearby = client.events_between(entry["id"], when - window, when + window)
    existing = find_duplicate_milestones(nearby, title, when)
    if existing:
        return {
            **result,
            "status": "exists",
            "event_id": existing[0].get("id"),
            "html_link": existing[0].get("htmlLink"),
        }
    if dry_run:
        return {**result, "status": "dry_run", "would_create": True, "event": event}
    event_id = "m" + uuid.uuid4().hex  # Google allows the letters a-v and digits
    marked = {
        **event,
        "id": event_id,
        "extendedProperties": {"private": {MARK: event_id}},
    }
    created = client.insert_event(entry["id"], marked)
    saved = client.get_event(entry["id"], created["id"])
    problems = verify_milestone_event(saved, event)
    if not has_mark(saved):
        problems.append("the mark of this package was not saved")
    if problems:
        raise CalendarError(
            f"saved event {created['id']} breaks the milestone rules: "
            + "; ".join(problems)
        )
    return {
        **result,
        "status": "created",
        "event_id": saved.get("id"),
        "html_link": saved.get("htmlLink"),
        "start": saved["start"].get("dateTime"),
        "end": saved["end"].get("dateTime"),
        "verified": True,
    }


def check_own_milestone(
    event: Mapping[str, Any], unmarked: bool = False
) -> _dt.datetime:
    """The time of ``event``; raise unless this package wrote it as a milestone.

    Meetings, all-day and repeating entries, and entries a person wrote are
    refused, so a wrong event id cannot change somebody's schedule. With
    ``unmarked``, an entry without the mark passes (milestones of older
    versions have none), if this account wrote it and all else fits.
    """
    at = event_time(event.get("start"))
    problems = []
    if not unmarked and not has_mark(event):
        problems.append(
            "it has no mark of this package (a person wrote or copied it, or an "
            "older version; if it is yours for certain, say so with --unmarked)"
        )
    if event.get("status") == "cancelled":
        problems.append("it is already removed")
    if not (event.get("creator") or {}).get("self"):
        problems.append("another account wrote it")
    if event.get("recurrence") or event.get("recurringEventId"):
        problems.append("it repeats")
    if event.get("attendees"):
        problems.append("it has guests")
    if at is None:
        problems.append("it is an all-day entry")
    else:
        problems += verify_milestone_event(event, event)
    if problems:
        raise CalendarError(
            f"event {event.get('id')} is not a milestone of this package: "
            + "; ".join(problems)
        )
    return at


def _open_milestone(calendar, event_id, client, unmarked):
    """(client, calendar entry, event, its time, common result fields)."""
    if not (event_id or "").strip():
        raise CalendarInputError("event id must be non-empty")
    client = client or GoogleCalendarClient(load_credentials())
    entries = client.calendar_list()
    verify_account(entries, client.credentials.account)
    entry = resolve_calendar(entries, calendar)
    event = client.get_event(entry["id"], event_id.strip())
    at = check_own_milestone(event, unmarked)
    result = {
        "account": client.credentials.account,
        "calendar": summarize_calendar(entry)["name"],
        "calendar_id": entry["id"],
        "event_id": event["id"],
        "before": {
            "title": event.get("summary"),
            "at": at.isoformat(),
            "note": event.get("description"),
        },
    }
    return client, entry, event, at, result


def edit_milestone(
    calendar: str,
    event_id: str,
    *,
    title: Optional[str] = None,
    at: Any = None,
    note: Optional[str] = None,
    dry_run: bool = False,
    unmarked: bool = False,
    client: Optional[GoogleCalendarClient] = None,
) -> dict:
    """Change title, time or note of a milestone this package wrote.

    What is None stays; an empty ``note`` removes the note. ``status`` is
    ``edited`` (written, read back and verified), ``unchanged`` or
    ``dry_run``. ``before`` holds the old values. ``unmarked`` also accepts a
    milestone of an older version, which has no mark. An entry that is no
    milestone of this package, that changed since it was read, or that would
    become a copy of another entry raises :class:`CalendarError`.
    """
    if title is None and at is None and note is None:
        raise CalendarInputError("nothing to change: pass a title, a time or a note")
    if title is not None:  # validate before any network
        title = check_title(title)
    when = None if at is None else parse_milestone_time(at)
    client, entry, event, old, result = _open_milestone(
        calendar, event_id, client, unmarked
    )
    when = when or old
    wanted = build_milestone_event(
        event.get("summary", "") if title is None else title,
        when,
        event.get("description") if note is None else note,
        color_id=event.get("colorId"),
    )
    wanted.setdefault("description", "")
    changes = {}
    if wanted["summary"] != event.get("summary"):
        changes["summary"] = wanted["summary"]
    if when != old:
        changes.update(start=wanted["start"], end=wanted["end"])
    if note is not None and wanted["description"] != (event.get("description") or ""):
        changes["description"] = wanted["description"]
    result.update(title=wanted["summary"], at=when.isoformat())
    if not changes:
        return {**result, "status": "unchanged"}
    window = _dt.timedelta(seconds=1)
    nearby = client.events_between(entry["id"], when - window, when + window)
    twins = find_duplicate_milestones(nearby, wanted["summary"], when)
    if any(twin.get("id") != event["id"] for twin in twins):
        raise CalendarError("another entry already has this title at this second")
    if dry_run:
        return {**result, "status": "dry_run", "changes": changes}
    client.patch_event(entry["id"], event, changes)
    saved = client.get_event(entry["id"], event["id"])
    problems = verify_milestone_event(saved, wanted)
    if "description" in changes and (
        (saved.get("description") or "") != changes["description"]
    ):
        problems.append("note differs from the requested note")
    if problems:
        raise CalendarError(
            f"edited event {event['id']} breaks the milestone rules: "
            + "; ".join(problems)
        )
    return {
        **result,
        "status": "edited",
        "html_link": saved.get("htmlLink"),
        "verified": True,
    }


def remove_milestone(
    calendar: str,
    event_id: str,
    *,
    dry_run: bool = False,
    unmarked: bool = False,
    client: Optional[GoogleCalendarClient] = None,
) -> dict:
    """Remove a milestone this package wrote.

    ``status`` is ``removed`` (and no longer listed) or ``dry_run``.
    ``before`` holds what is needed to write it again. ``unmarked`` as in
    :func:`edit_milestone`.
    """
    client, entry, event, at, result = _open_milestone(
        calendar, event_id, client, unmarked
    )
    if dry_run:
        return {**result, "status": "dry_run", "would_remove": True}
    client.delete_event(entry["id"], event)
    window = _dt.timedelta(seconds=1)
    left = client.events_between(entry["id"], at - window, at + window)
    if any(e.get("id") == event["id"] for e in left):
        raise CalendarError(f"event {event['id']} is still listed after the removal")
    return {**result, "status": "removed", "verified": True}


# EOF
