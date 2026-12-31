#!/usr/bin/env python3
# File: src/scitex_notification/_calendar/_rings.py

"""When to ring the phone before a meeting.

Works on the event rows of :func:`list_events`. Nothing here reads a calendar
or places a call: :func:`ring_due` is given the function that rings.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping


@dataclass(frozen=True)
class Lead:
    """Ring ``minutes`` before the start, or late until ``latest`` minutes before."""

    minutes: int
    latest: int


#: Once between three hours and one hour before, once a quarter before.
LEADS = (Lead(120, 60), Lead(15, 1))
#: Calls for one ring when the phone is not reached.
MAX_TRIES = 3


def plan_rings(
    events: Iterable[Mapping[str, Any]], leads: Iterable[Lead] = LEADS
) -> list[dict]:
    """The rings for ``events``, by time.

    All-day entries, entries marked Free or declined, and milestones (zero
    duration) do not ring. A moved meeting gets new rings, as ``key`` holds
    its start.
    """
    leads = tuple(leads)
    rings = {}
    for event in events:
        if event["all_day"] or not event["busy"] or event["start"] == event["end"]:
            continue
        start = _dt.datetime.fromisoformat(event["start"])
        for lead in leads:
            # The same meeting in two calendars has one key and rings once.
            key = json.dumps(
                [
                    start.astimezone(_dt.timezone.utc).isoformat(),
                    event["title"],
                    lead.minutes,
                ],
                ensure_ascii=False,
            )
            rings[key] = {
                "key": key,
                "title": event["title"],
                "start": start.isoformat(),
                "ring_at": (start - _dt.timedelta(minutes=lead.minutes)).isoformat(),
                "ring_until": (start - _dt.timedelta(minutes=lead.latest)).isoformat(),
            }
    return sorted(
        rings.values(), key=lambda r: _dt.datetime.fromisoformat(r["ring_at"])
    )


def due_rings(
    rings: Iterable[Mapping[str, Any]], now: _dt.datetime, done: Iterable[str] = ()
) -> list[Mapping[str, Any]]:
    """The rings whose window holds ``now`` and that are not in ``done``."""
    done = set(done)
    return [
        ring
        for ring in rings
        if ring["key"] not in done
        and _dt.datetime.fromisoformat(ring["ring_at"])
        <= now
        <= _dt.datetime.fromisoformat(ring["ring_until"])
    ]


def ring_text(due: Iterable[Mapping[str, Any]], now: _dt.datetime) -> str:
    """What the phone says, in Japanese: how long is left, when, and what."""
    lines = []
    for ring in due:
        start = _dt.datetime.fromisoformat(ring["start"])
        left = max(1, round((start - now).total_seconds() / 60))
        hours, minutes = divmod(left, 60)
        wait = (f"{hours}時間" if hours else "") + (f"{minutes}分" if minutes else "")
        clock = f"{start.hour}時" + (f"{start.minute}分" if start.minute else "")
        lines.append(f"あと{wait}で、{clock}から{ring['title'] or '予定'}です。")
    return "".join(lines)


def _write(state: Path, tries: Mapping[str, list], now: _dt.datetime) -> None:
    kept = {k: v for k, v in tries.items() if _dt.datetime.fromisoformat(v[0]) > now}
    state.parent.mkdir(parents=True, exist_ok=True)
    fresh = state.with_name(state.name + ".new")
    fresh.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
    os.replace(fresh, state)


def ring_due(
    events: Iterable[Mapping[str, Any]],
    now: _dt.datetime,
    ring: Callable[[list[Mapping[str, Any]]], bool],
    state: Path,
    leads: Iterable[Lead] = LEADS,
) -> list[Mapping[str, Any]]:
    """Ring once for everything due at ``now`` and remember it in ``state``.

    ``ring`` gets all due rings in one call and returns whether the phone was
    reached. Each try is written down BEFORE the call, so a full disk or a
    crash can never make the phone ring every minute; a file that cannot be
    read or written raises and nothing rings. After a failed call the next run
    tries again while the window lasts, ``MAX_TRIES`` times at most. Runs must
    not overlap.
    """
    # key -> [start of the meeting, tries so far]
    tries = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}
    over = [key for key, (_, count) in tries.items() if count >= MAX_TRIES]
    due = due_rings(plan_rings(events, leads), now, over)
    if not due:
        return []
    for item in due:
        count = tries.get(item["key"], [None, 0])[1]
        tries[item["key"]] = [item["start"], count + 1]
    _write(state, tries, now)
    if not ring(due):
        return []
    for item in due:
        tries[item["key"]][1] = MAX_TRIES
    _write(state, tries, now)
    return due


# EOF
