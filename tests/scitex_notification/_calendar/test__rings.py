"""When the phone rings before invented meetings; nothing is called."""

import datetime as dt

import pytest

from scitex_notification._calendar._rings import due_rings, plan_rings, ring_due


def meeting(**changes):
    row = {
        "calendar": "Work",
        "title": "架空の会議",
        "start": "2027-01-05T14:00:00+09:00",
        "end": "2027-01-05T15:00:00+09:00",
        "all_day": False,
        "busy": True,
    }
    return row | changes


def at(clock):
    return dt.datetime.fromisoformat(f"2027-01-05T{clock}:00+09:00")


def run(events, clock, state, answered=True):
    """The number of calls made by one run at ``clock``."""
    calls = []
    ring_due(events, at(clock), lambda due: calls.append(due) or answered, state)
    return len(calls)


def test_a_meeting_rings_two_hours_and_fifteen_minutes_before():
    # Arrange
    events = [meeting()]
    # Act
    times = [ring["ring_at"][11:16] for ring in plan_rings(events)]
    # Assert
    assert times == ["12:00", "13:45"]


@pytest.mark.parametrize(
    "changes",
    [
        {"all_day": True, "start": "2027-01-05", "end": "2027-01-06"},
        {"busy": False},
        {"end": "2027-01-05T14:00:00+09:00"},
    ],
    ids=["all-day", "free-or-declined", "milestone"],
)
def test_entries_that_are_no_meeting_do_not_ring(changes):
    # Arrange
    events = [meeting(**changes)]
    # Act
    rings = plan_rings(events)
    # Assert
    assert rings == []


@pytest.mark.parametrize(
    ("clock", "count"),
    [
        ("11:59", 0),
        ("12:00", 1),
        ("13:00", 1),
        ("13:01", 0),
        ("13:44", 0),
        ("13:45", 1),
        ("13:59", 1),
        ("14:00", 0),
    ],
)
def test_a_late_run_still_rings_only_inside_its_window(clock, count):
    # Arrange
    rings = plan_rings([meeting()])
    # Act
    due = due_rings(rings, at(clock))
    # Assert
    assert len(due) == count


def test_every_minute_of_the_day_rings_exactly_twice(tmp_path):
    # Arrange
    state = tmp_path / "rings.json"
    clocks = [f"{hour:02}:{minute:02}" for hour in range(24) for minute in range(60)]
    # Act
    calls = [clock for clock in clocks if run([meeting()], clock, state)]
    # Assert
    assert calls == ["12:00", "13:45"]


def test_a_failed_call_is_tried_again(tmp_path):
    # Arrange
    state = tmp_path / "rings.json"
    run([meeting()], "13:45", state, answered=False)
    # Act
    calls = run([meeting()], "13:46", state)
    # Assert
    assert calls == 1


def test_a_moved_meeting_rings_for_its_new_time(tmp_path):
    # Arrange
    state = tmp_path / "rings.json"
    run([meeting()], "12:00", state)
    moved = meeting(start="2027-01-05T17:00:00+09:00", end="2027-01-05T18:00:00+09:00")
    # Act
    calls = run([moved], "15:00", state)
    # Assert
    assert calls == 1


def test_two_meetings_at_once_and_a_copied_one_make_one_call(tmp_path):
    # Arrange
    copied = meeting(
        calendar="Shared",
        start="2027-01-05T05:00:00+00:00",
        end="2027-01-05T06:00:00+00:00",
    )
    calls = []
    # Act
    ring_due(
        [meeting(), copied, meeting(title="別の会議")],
        at("13:45").astimezone(dt.timezone.utc),
        lambda due: calls.append([ring["title"] for ring in due]) or True,
        tmp_path / "rings.json",
    )
    # Assert
    assert calls == [["架空の会議", "別の会議"]]
