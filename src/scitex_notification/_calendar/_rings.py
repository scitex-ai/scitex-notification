#!/usr/bin/env python3
# File: src/scitex_notification/_calendar/_rings.py

"""When to ring before a meeting.

Works on the event rows of :func:`list_events`. Nothing here reads a calendar
or rings: :func:`ring_due` is given the function that rings.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional
from zoneinfo import ZoneInfo

from .._local_config import read_config_section
from ._rules import TIMEZONE, CalendarInputError

SECTION = "meeting_rings"


@dataclass(frozen=True)
class Lead:
    """Ring ``minutes`` before the start, or late until ``latest`` minutes before."""

    minutes: int
    latest: int


#: Once between three hours and one hour before, once a quarter before.
LEADS = (Lead(120, 60), Lead(15, 1))
#: Tries for one ring that is clearly refused each time.
MAX_TRIES = 3
#: An entry this long (00:00-23:59 too) is a day off or a trip, not a meeting.
DAY_LONG = _dt.timedelta(hours=23, minutes=59)
#: The memory outlives the start, as a meeting may be moved while it begins.
REMEMBER = _dt.timedelta(days=1)


@dataclass(frozen=True)
class RingConfig:
    """No ring from ``quiet_from`` until ``quiet_to`` (Asia/Tokyo).

    The same time twice means no quiet hours.
    """

    quiet_from: _dt.time = _dt.time(22)
    quiet_to: _dt.time = _dt.time(7)

    def is_quiet(self, now: _dt.datetime) -> bool:
        clock = now.astimezone(ZoneInfo(TIMEZONE)).time()
        if self.quiet_from <= self.quiet_to:
            return self.quiet_from <= clock < self.quiet_to
        return clock >= self.quiet_from or clock < self.quiet_to


def _clock(name: str, value: Any) -> _dt.time:
    try:
        if isinstance(value, int) and not isinstance(value, bool):
            # YAML reads an unquoted 22:00 as the number 1320.
            return _dt.time(value // 60, value % 60)
        return _dt.datetime.strptime(value, "%H:%M").time()
    except (TypeError, ValueError):
        raise CalendarInputError(
            f"notification.{SECTION}.{name} must be a time like 22:00, got {value!r}"
        ) from None


def load_ring_config(config_path: Optional[Path | str] = None) -> RingConfig:
    """Read ``notification.meeting_rings`` from the package's config files."""
    found = read_config_section(SECTION, config_path)
    return RingConfig(
        **{
            name: _clock(name, found[name])
            for name in ("quiet_from", "quiet_to")
            if found.get(name) is not None
        }
    )


def _rings_at_all(copies: list[Mapping[str, Any]]) -> bool:
    """Whether a meeting, given as its copies in all calendars, may ring."""
    answers = {copy["response"] for copy in copies}
    if "declined" in answers:
        return False
    return "needsAction" not in answers or bool(answers & {"accepted", "tentative"})


def plan_rings(
    events: Iterable[Mapping[str, Any]], leads: Iterable[Lead] = LEADS
) -> list[dict]:
    """The rings for ``events``, by time.

    Silent are all-day and day-long entries, milestones (zero duration),
    entries marked Free, everything that is no ordinary event (out of office,
    focus time, birthday, ...), invitations without an answer, and meetings
    declined in any calendar, also where another calendar shows a copy.
    """
    leads = tuple(leads)
    meetings = defaultdict(list)
    for event in events:
        meetings[event["meeting"]].append(event)
    rings = []
    for name, copies in meetings.items():
        if not _rings_at_all(copies):
            continue
        for event in copies:
            if event["all_day"] or not event["busy"]:
                continue
            start = _dt.datetime.fromisoformat(event["start"])
            length = _dt.datetime.fromisoformat(event["end"]) - start
            if event["event_type"] != "default":
                continue
            if not _dt.timedelta(0) < length < DAY_LONG:
                continue
            for lead in leads:
                before = _dt.timedelta(minutes=lead.minutes)
                latest = _dt.timedelta(minutes=lead.latest)
                rings.append(
                    {
                        "meeting": name,
                        "lead": lead.minutes,
                        "title": event["title"],
                        "start": start.isoformat(),
                        "ring_at": (start - before).isoformat(),
                        "ring_until": (start - latest).isoformat(),
                    }
                )
            break  # the other copies are the same meeting
    return sorted(rings, key=lambda r: _dt.datetime.fromisoformat(r["ring_at"]))


def due_rings(
    rings: Iterable[Mapping[str, Any]],
    now: _dt.datetime,
    config: RingConfig = RingConfig(),
) -> list[Mapping[str, Any]]:
    """The rings whose window holds ``now``; none in quiet hours."""
    if config.is_quiet(now):
        return []
    return [
        ring
        for ring in rings
        if _dt.datetime.fromisoformat(ring["ring_at"])
        <= now
        <= _dt.datetime.fromisoformat(ring["ring_until"])
    ]


def ring_text(due: Iterable[Mapping[str, Any]], now: _dt.datetime) -> str:
    """The words for the ring, in Japanese: how long is left, when, and what."""
    lines = []
    for ring in due:
        start = _dt.datetime.fromisoformat(ring["start"])
        left = max(1, round((start - now).total_seconds() / 60))
        hours, minutes = divmod(left, 60)
        wait = (f"{hours}時間" if hours else "") + (f"{minutes}分" if minutes else "")
        clock = f"{start.hour}時" + (f"{start.minute}分" if start.minute else "")
        lines.append(f"あと{wait}で、{clock}から{ring['title'] or '予定'}です。")
    return "".join(lines)


def _write(state: Path, memory: Mapping[str, dict], now: _dt.datetime) -> None:
    kept = {
        key: entry
        for key, entry in memory.items()
        if _dt.datetime.fromisoformat(entry["start"]) > now - REMEMBER
    }
    state.parent.mkdir(parents=True, exist_ok=True)
    fresh = state.with_name(state.name + ".new")
    fresh.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
    os.replace(fresh, state)


def _same_ring(ring: Mapping[str, Any], entry: Optional[Mapping[str, Any]]) -> bool:
    """Whether ``entry`` remembers this ring: the start moved by less than the lead."""
    if entry is None:
        return False
    old = _dt.datetime.fromisoformat(entry["start"])
    moved = abs(_dt.datetime.fromisoformat(ring["start"]) - old)
    return moved < _dt.timedelta(minutes=ring["lead"])


def ring_due(
    events: Iterable[Mapping[str, Any]],
    now: _dt.datetime,
    ring: Callable[[list[Mapping[str, Any]]], bool],
    state: Path,
    config: RingConfig = RingConfig(),
    leads: Iterable[Lead] = LEADS,
) -> list[Mapping[str, Any]]:
    """Ring once for everything due at ``now``; return what counts as rung.

    A meeting rings once per lead, whatever happens to its title or to its
    copies. After a ring it rings again only when its start moved by at least
    the lead (two hours, a quarter of an hour).

    ``ring`` gets all due rings in one call. It returns False ONLY when the
    ring was clearly refused; that alone is tried again, ``MAX_TRIES`` times
    in all. When it is not known whether it rang (timeout, broken line) it
    returns True or raises: both count as rung. The ring is written into
    ``state`` before the call, so a crash or a full disk cannot repeat it; a
    file that cannot be read or written raises and nothing rings.

    One machine only, one run at a time: two state files would ring twice.
    """
    memory = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}
    due = {}
    for item in due_rings(plan_rings(events, leads), now, config):
        key = f"{item['lead']} {item['meeting']}"
        entry = memory.get(key)
        known = _same_ring(item, entry)
        if known and entry["rung"]:
            continue
        due[key] = item
        refused = entry["refused"] if known else 0
        memory[key] = {"start": item["start"], "rung": True, "refused": refused}
    if not due:
        return []
    _write(state, memory, now)
    if ring(list(due.values())) is not False:
        return list(due.values())
    for key in due:
        memory[key]["refused"] += 1
        memory[key]["rung"] = memory[key]["refused"] >= MAX_TRIES
    _write(state, memory, now)
    return []


# EOF
