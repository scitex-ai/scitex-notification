"""Range, calendar choice and event summary on real API payload shapes."""

import pytest

from scitex_notification import CalendarError, CalendarInputError, list_events
from scitex_notification._calendar._events import select_calendars, summarize_event

ENTRIES = [
    {"id": "dev@example.org", "summary": "dev@example.org", "accessRole": "owner"},
    {"id": "h@group", "summary": "Holidays", "accessRole": "reader"},
    {"id": "b@group", "summary": "Busy only", "accessRole": "freeBusyReader"},
]
TIMED = {
    "iCalUID": "m1@example.org",
    "summary": "Meeting",
    "description": "private text",
    "start": {"dateTime": "2026-12-29T04:00:00Z"},
    "end": {"dateTime": "2026-12-29T05:00:00Z"},
}


def test_end_before_start_is_refused_before_any_network():
    # Arrange
    start, end = "2026-12-29T15:00+09:00", "2026-12-29T14:00+09:00"
    # Act
    call = lambda: list_events(start, end)  # noqa: E731
    # Assert
    with pytest.raises(CalendarInputError, match="is not after start"):
        call()


def test_calendar_without_event_access_is_named_not_dropped():
    # Arrange
    entries = ENTRIES
    # Act
    readable, hidden = select_calendars(entries)
    # Assert
    assert ([e["id"] for e in readable], hidden) == (
        ["dev@example.org", "h@group"],
        ["Busy only"],
    )


def test_unknown_calendar_name_lists_what_is_visible():
    # Arrange
    name = "Holiday"
    # Act
    call = lambda: select_calendars(ENTRIES, name)  # noqa: E731
    # Assert
    with pytest.raises(CalendarError, match="visible:"):
        call()


def test_timed_event_is_shown_in_tokyo_time_without_description():
    # Arrange
    event = TIMED
    # Act
    row = summarize_event(event, "Work")
    # Assert
    assert row == {
        "calendar": "Work",
        "title": "Meeting",
        "start": "2026-12-29T13:00:00+09:00",
        "end": "2026-12-29T14:00:00+09:00",
        "all_day": False,
        "busy": True,
        "meeting": "m1@example.org",
        "response": None,
        "event_type": "default",
    }


def test_all_day_event_keeps_its_dates():
    # Arrange
    event = {"start": {"date": "2026-12-29"}, "end": {"date": "2026-12-30"}}
    # Act
    row = summarize_event(event, "Work")
    # Assert
    assert (row["start"], row["end"], row["all_day"]) == (
        "2026-12-29",
        "2026-12-30",
        True,
    )


@pytest.mark.parametrize(
    "extra",
    [
        {"transparency": "transparent"},
        {"attendees": [{"self": True, "responseStatus": "declined"}]},
    ],
)
def test_free_or_declined_event_is_not_busy(extra):
    # Arrange
    event = {**TIMED, **extra}
    # Act
    row = summarize_event(event, "Work")
    # Assert
    assert row["busy"] is False


def test_copies_of_one_date_of_a_repeating_meeting_share_their_name():
    # Arrange
    utc = {"originalStartTime": {"dateTime": "2026-12-29T04:00:00Z"}}
    tokyo = {"originalStartTime": {"dateTime": "2026-12-29T13:00:00+09:00"}}
    moved = {"start": {"dateTime": "2026-12-29T06:00:00Z"}, "summary": "Renamed"}
    # Act
    names = {
        summarize_event({**TIMED, **extra}, "Work")["meeting"]
        for extra in (utc, tokyo, {**utc, **moved})
    }
    # Assert
    assert names == {"m1@example.org 2026-12-29T13:00:00+09:00"}
