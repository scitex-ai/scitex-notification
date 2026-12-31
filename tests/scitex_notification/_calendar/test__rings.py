"""When it rings before invented meetings; nothing is called."""

import datetime as dt

import pytest

from scitex_notification import CalendarInputError
from scitex_notification._calendar._rings import (
    RingConfig,
    load_ring_config,
    plan_rings,
    ring_due,
    ring_text,
)

CLOCKS = [f"{hour:02}:{minute:02}" for hour in range(24) for minute in range(60)]


def meeting(start="14:00", end="15:00", **changes):
    row = {
        "calendar": "Work",
        "title": "架空の会議",
        "start": f"2027-01-05T{start}:00+09:00",
        "end": f"2027-01-05T{end}:00+09:00",
        "all_day": False,
        "busy": True,
        "meeting": "m1@example.org",
        "response": None,
        "event_type": "default",
    }
    return row | changes


def at(clock):
    return dt.datetime.fromisoformat(f"2027-01-05T{clock}:00+09:00")


def run(events, clock, state, answer=True, **options):
    """The number of calls made by one run at ``clock``."""
    calls = []
    ring_due(
        events, at(clock), lambda due: calls.append(due) or answer, state, **options
    )
    return len(calls)


def day(events, state, clocks=CLOCKS, **options):
    """The times that ring when a run is made every minute."""
    return [clock for clock in clocks if run(events, clock, state, **options)]


@pytest.fixture
def state(tmp_path):
    return tmp_path / "rings.json"


# --- which entries ring ----------------------------------------------------


def test_a_meeting_rings_twice_on_its_day(state):
    # Arrange
    events = [meeting()]
    # Act
    rung = day(events, state)
    # Assert
    assert rung == ["12:00", "13:45"]


@pytest.mark.parametrize(
    "changes",
    [
        {"all_day": True, "start": "2027-01-05", "end": "2027-01-06"},
        {"busy": False},
        {"end": "2027-01-05T14:00:00+09:00"},
        {
            "start": "2027-01-05T00:00:00+09:00",
            "end": "2027-01-05T23:59:00+09:00",
        },
        {"end": "2027-01-07T15:00:00+09:00"},
        {"event_type": "outOfOffice"},
        {"event_type": "focusTime"},
        {"response": "needsAction"},
    ],
    ids=[
        "all-day",
        "free",
        "milestone",
        "nearly-a-day",
        "two-days",
        "out-of-office",
        "focus-time",
        "unanswered",
    ],
)
def test_entries_that_are_no_agreed_meeting_do_not_ring(changes):
    # Arrange
    events = [{**meeting(), **changes}]
    # Act
    rings = plan_rings(events)
    # Assert
    assert rings == []


@pytest.mark.parametrize(
    ("answers", "count"),
    [
        (["declined", None], 0),
        ([None, "declined"], 0),
        (["accepted", "declined"], 0),
        (["needsAction", None], 0),
        (["accepted", None], 2),
        (["tentative", None], 2),
        (["needsAction", "accepted"], 2),
    ],
)
def test_the_answer_in_one_calendar_counts_for_every_copy(answers, count):
    # Arrange
    copies = [
        meeting(response=answer, busy=answer != "declined", calendar=str(place))
        for place, answer in enumerate(answers)
    ]
    # Act
    rings = plan_rings(copies)
    # Assert
    assert len(rings) == count


def test_declining_one_meeting_leaves_the_others(state):
    # Arrange
    other = meeting(meeting="m2@example.org", response="declined", busy=False)
    # Act
    rung = day([meeting(), other], state)
    # Assert
    assert rung == ["12:00", "13:45"]


# --- quiet hours -----------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "end", "rung"),
    [
        ("08:00", "09:00", ["07:00", "07:45"]),
        ("07:10", "08:00", ["07:00"]),
        ("03:00", "04:00", []),
        ("23:00", "23:30", ["21:00"]),
    ],
)
def test_it_never_rings_at_night(state, start, end, rung):
    # Arrange
    events = [meeting(start, end)]
    # Act
    found = day(events, state)
    # Assert
    assert found == rung


def test_quiet_hours_are_japanese_time(state):
    # Arrange
    now = at("06:30").astimezone(dt.timezone.utc)
    calls = []
    # Act
    ring_due([meeting("08:00", "09:00")], now, calls.append, state)
    # Assert
    assert calls == []


@pytest.mark.parametrize(
    ("text", "config"),
    [
        ("", RingConfig(dt.time(22), dt.time(7))),
        (
            "quiet_from: 21:30\n    quiet_to: 08:15",
            RingConfig(dt.time(21, 30), dt.time(8, 15)),
        ),
        ("quiet_to: '06:00'", RingConfig(dt.time(22), dt.time(6))),
    ],
    ids=["default", "unquoted", "one-of-them"],
)
def test_quiet_hours_are_read_from_the_settings(tmp_path, text, config):
    # Arrange
    path = tmp_path / "config.yaml"
    path.write_text(f"notification:\n  meeting_rings:\n    {text}\n")
    # Act
    found = load_ring_config(path)
    # Assert
    assert found == config


def test_a_wrong_quiet_time_is_refused_not_ignored(tmp_path):
    # Arrange
    path = tmp_path / "config.yaml"
    path.write_text("notification:\n  meeting_rings:\n    quiet_from: late\n")
    # Act
    call = lambda: load_ring_config(path)  # noqa: E731
    # Assert
    with pytest.raises(CalendarInputError, match="quiet_from"):
        call()


def test_the_same_time_twice_switches_quiet_hours_off(state):
    # Arrange
    config = RingConfig(dt.time(0), dt.time(0))
    # Act
    rung = day([meeting("03:00", "04:00")], state, config=config)
    # Assert
    assert rung == ["01:00", "02:45"]


# --- never twice -----------------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        {"title": "新しい名前"},
        {"calendar": "Team"},
        {"start": "2027-01-05T14:05:00+09:00"},
        {"start": "2027-01-05T13:50:00+09:00"},
        {"start": "2027-01-05T05:00:00+00:00"},
    ],
    ids=["renamed", "other-copy", "5-min-later", "10-min-earlier", "other-zone"],
)
def test_a_small_change_after_the_ring_does_not_ring_again(state, changes):
    # Arrange
    run([meeting()], "12:00", state)
    changed = [{**meeting(), **changes}]
    # Act
    calls = sum(run(changed, clock, state) for clock in ("12:01", "12:10", "12:40"))
    # Assert
    assert calls == 0


def test_many_small_moves_do_not_add_up_to_a_ring_each(state):
    # Arrange
    starts = ["14:00", "14:05", "14:10", "14:14"]
    # Act
    calls = sum(run([meeting(start)], "13:59", state) for start in starts)
    # Assert
    assert calls == 1


def test_a_meeting_moved_as_it_begins_does_not_ring_again(state):
    # Arrange
    run([meeting()], "13:45", state)
    moved = [meeting("14:10")]
    # Act
    calls = run([meeting()], "13:50", state) + run(moved, "14:01", state)
    # Assert
    assert calls == 0


def test_a_meeting_moved_by_hours_rings_for_its_new_time(state):
    # Arrange
    run([meeting()], "12:00", state)
    # Act
    rung = day([meeting("17:00", "18:00")], state, CLOCKS[12 * 60 :])
    # Assert
    assert rung == ["15:00", "16:45"]


def test_two_meetings_at_once_and_a_copy_make_one_call(state):
    # Arrange
    copy = meeting(calendar="Team")
    other = meeting(meeting="m2@example.org", title="別の会議")
    calls = []
    # Act
    ring_due(
        [meeting(), copy, other],
        at("13:45").astimezone(dt.timezone.utc),
        lambda due: calls.append([ring["title"] for ring in due]),
        state,
    )
    # Assert
    assert calls == [["架空の会議", "別の会議"]]


def _raised(call):
    """The kind of error the call raises, or None when it goes through."""
    try:
        call()
    except Exception as error:
        return type(error)
    return None


def test_a_lost_answer_counts_as_rung(state):
    # Arrange
    def lost(due):
        raise TimeoutError("no answer")

    # Act
    raised = _raised(lambda: ring_due([meeting()], at("12:00"), lost, state))
    calls = run([meeting()], "12:01", state)
    # Assert
    assert (raised, calls) == (TimeoutError, 0)


def test_an_unclear_answer_counts_as_rung(state):
    # Arrange
    run([meeting()], "12:00", state, answer=None)
    # Act
    calls = run([meeting()], "12:01", state)
    # Assert
    assert calls == 0


def test_a_clear_refusal_is_tried_three_times_in_all(state):
    # Arrange
    clocks = CLOCKS[12 * 60 : 13 * 60]
    # Act
    rung = day([meeting()], state, clocks, answer=False)
    # Assert
    assert rung == ["12:00", "12:01", "12:02"]


def test_no_call_when_the_memory_cannot_be_written(tmp_path):
    # Arrange
    blocked = tmp_path / "file"
    blocked.write_text("")
    calls = []
    # Act
    raised = _raised(
        lambda: ring_due([meeting()], at("13:45"), calls.append, blocked / "rings.json")
    )
    # Assert
    assert (raised is not None and issubclass(raised, OSError), calls) == (True, [])


# --- the words -------------------------------------------------------------


@pytest.mark.parametrize(
    ("clock", "start", "title", "text"),
    [
        ("12:00", "14:00", "架空の会議", "あと2時間で、14時から架空の会議です。"),
        ("12:10", "13:35", None, "あと1時間25分で、13時35分から予定です。"),
        ("13:45", "14:00", "架空の会議", "あと15分で、14時から架空の会議です。"),
    ],
)
def test_the_words_say_how_long_is_left(clock, start, title, text):
    # Arrange
    due = [{"start": at(start).isoformat(), "title": title}]
    # Act
    spoken = ring_text(due, at(clock))
    # Assert
    assert spoken == text
