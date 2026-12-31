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


def _read_done(state: Path) -> dict[str, str]:
    """key -> start of the rings already made; a damaged file raises."""
    return json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}


def ring_due(
    events: Iterable[Mapping[str, Any]],
    now: _dt.datetime,
    ring: Callable[[list[Mapping[str, Any]]], bool],
    state: Path,
    leads: Iterable[Lead] = LEADS,
) -> list[Mapping[str, Any]]:
    """Ring once for everything due at ``now`` and remember it in ``state``.

    ``ring`` gets all due rings in one call and returns whether the phone was
    reached. After a failure nothing is remembered, so the next run tries
    again while the window lasts. Runs must not overlap.
    """
    done = _read_done(state)
    due = due_rings(plan_rings(events, leads), now, done)
    if not due or not ring(due):
        return []
    done.update({r["key"]: r["start"] for r in due})
    kept = {k: s for k, s in done.items() if _dt.datetime.fromisoformat(s) > now}
    state.parent.mkdir(parents=True, exist_ok=True)
    fresh = state.with_name(state.name + ".new")
    fresh.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
    os.replace(fresh, state)
    return due


# EOF
