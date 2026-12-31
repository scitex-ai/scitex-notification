"""Editing and removing milestones against a local calendar server (invented data)."""

import http.server
import json
import threading
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from scitex_notification import CalendarError, CalendarInputError
from scitex_notification._calendar._client import GoogleCalendarClient
from scitex_notification._calendar._milestone import (
    MARK,
    add_milestone,
    edit_milestone,
    remove_milestone,
)

ACCOUNT = "dev@example.org"
OLD = {"dateTime": "2026-11-28T18:24:40+09:00", "timeZone": "Asia/Tokyo"}
MILESTONE = {
    "id": "m1",
    "etag": '"1"',
    "status": "confirmed",
    "summary": "cut tit",
    "description": "old note",
    "creator": {"email": ACCOUNT, "self": True},
    "start": OLD,
    "end": OLD,
    "transparency": "transparent",
    "visibility": "private",
    "reminders": {"useDefault": False},
    "extendedProperties": {"private": {MARK: "m1"}},
}
LATER = {"dateTime": "2026-11-28T19:24:40+09:00"}
FOREIGN = {
    "written-by-hand": {"extendedProperties": {}},
    "copied-by-hand": {"extendedProperties": {"private": {MARK: "m0"}}},
    "other-account": {"creator": {"email": "x@example.org"}},
    "meeting": {"end": LATER, "transparency": "opaque"},
    "all-day": {"start": {"date": "2026-11-28"}, "end": {"date": "2026-11-29"}},
    "repeating": {"recurrence": ["RRULE:FREQ=DAILY"]},
    "with-guests": {"attendees": [{"email": "x@example.org"}]},
    "removed": {"status": "cancelled"},
}


class _Calendar(http.server.BaseHTTPRequestHandler):
    def answer(self, body, status=200):
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode() if body is not None else b"")

    def do_GET(self):  # noqa: N802
        path = urlsplit(self.path).path
        events = self.server.events
        if path.endswith("/calendarList"):
            entry = {"id": ACCOUNT, "summary": "Work", "accessRole": "owner"}
            self.answer({"items": [{**entry, "primary": True}]})
        elif path.endswith("/events"):
            self.answer({"items": list(events.values())})
        else:
            self.answer(events[path.rsplit("/", 1)[1]])

    def change(self):
        self.server.writes.append(self.command)
        event = self.server.events[urlsplit(self.path).path.rsplit("/", 1)[1]]
        if self.server.raced or self.headers["If-Match"] != event["etag"]:
            self.answer({"error": {"message": "Precondition Failed"}}, 412)
            return None
        return event

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.writes.append("POST")
        event = {**body, "etag": '"1"', "creator": {"self": True}}
        self.server.events[body["id"]] = event
        self.answer(event)

    def do_PATCH(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        event = self.change()
        if event is not None:
            event.update(body, etag='"2"')
            self.answer(event)

    def do_DELETE(self):  # noqa: N802
        event = self.change()
        if event is not None:
            del self.server.events[event["id"]]
            self.answer(None, 204)

    def log_message(self, *_):
        pass


@pytest.fixture
def server():
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Calendar) as running:
        running.events = {"m1": dict(MILESTONE)}
        running.writes = []
        running.raced = False
        thread = threading.Thread(
            target=running.serve_forever, args=(0.01,), daemon=True
        )
        thread.start()
        running.client = GoogleCalendarClient(
            SimpleNamespace(account=ACCOUNT), "local-only"
        )
        running.client.api = f"http://127.0.0.1:{running.server_address[1]}"
        yield running
        running.shutdown()
        thread.join(5)


def test_new_title_leaves_time_and_note(server):
    # Arrange
    title = "whole title"
    # Act
    result = edit_milestone("Work", "m1", title=title, client=server.client)
    # Assert
    assert (result["status"], result["before"]["title"], server.events["m1"]) == (
        "edited",
        "cut tit",
        {**MILESTONE, "summary": title, "etag": '"2"'},
    )


def test_new_time_moves_start_and_end_together(server):
    # Arrange
    at = "2026-11-28T10:00:00Z"
    # Act
    edit_milestone("Work", "m1", at=at, client=server.client)
    event = server.events["m1"]
    # Assert
    assert event["start"] == event["end"] and "T19:00:00" in event["start"]["dateTime"]


def test_empty_note_removes_the_note(server):
    # Arrange
    note = ""
    # Act
    edit_milestone("Work", "m1", note=note, client=server.client)
    # Assert
    assert server.events["m1"]["description"] == ""


def test_same_values_write_nothing(server):
    # Arrange
    title = MILESTONE["summary"]
    # Act
    result = edit_milestone("Work", "m1", title=title, client=server.client)
    # Assert
    assert (result["status"], server.writes) == ("unchanged", [])


def test_nothing_to_change_is_an_input_error(server):
    # Arrange
    client = server.client
    # Act
    call = lambda: edit_milestone("Work", "m1", client=client)  # noqa: E731
    # Assert
    with pytest.raises(CalendarInputError, match="nothing to change"):
        call()


def test_removal_deletes_and_returns_the_old_values(server):
    # Arrange
    expected = {"title": "cut tit", "at": OLD["dateTime"], "note": "old note"}
    # Act
    result = remove_milestone("Work", "m1", client=server.client)
    # Assert
    assert (result["status"], result["before"], server.events) == (
        "removed",
        expected,
        {},
    )


def _refusal(call):
    """The words of the CalendarError the call raises, or "" when it goes through."""
    try:
        call()
    except CalendarError as error:
        return str(error)
    return ""


CHANGES = [
    pytest.param(lambda c, **k: edit_milestone("Work", "m1", title="T", client=c, **k)),
    pytest.param(lambda c, **k: remove_milestone("Work", "m1", client=c, **k)),
]


@pytest.mark.parametrize("change", CHANGES, ids=["edit", "remove"])
def test_dry_run_writes_nothing(server, change):
    # Arrange
    client = server.client
    # Act
    result = change(client, dry_run=True)
    # Assert
    assert (result["status"], server.writes) == ("dry_run", [])


@pytest.mark.parametrize("change", CHANGES, ids=["edit", "remove"])
@pytest.mark.parametrize("kind", FOREIGN)
def test_entry_that_is_no_own_milestone_is_never_touched(server, change, kind):
    # Arrange
    server.events["m1"].update(FOREIGN[kind])
    # Act
    message = _refusal(lambda: change(server.client))
    # Assert
    assert ("not a milestone of this package" in message, server.writes) == (True, [])


@pytest.mark.parametrize("change", CHANGES, ids=["edit", "remove"])
def test_entry_changed_by_someone_meanwhile_is_kept(server, change):
    # Arrange
    server.raced = True
    # Act
    message = _refusal(lambda: change(server.client))
    # Assert
    assert ("HTTP 412" in message, server.events) == (True, {"m1": MILESTONE})


def test_edit_that_would_copy_another_entry_is_refused(server):
    # Arrange
    server.events["m2"] = {**MILESTONE, "id": "m2", "summary": "T"}
    # Act
    message = _refusal(
        lambda: edit_milestone("Work", "m1", title="T", client=server.client)
    )
    # Assert
    assert ("already has this title" in message, server.writes) == (True, [])


@pytest.mark.parametrize("change", CHANGES, ids=["edit", "remove"])
def test_old_milestone_without_a_mark_needs_the_switch(server, change):
    # Arrange
    server.events["m1"]["extendedProperties"] = {}
    # Act
    result = change(server.client, unmarked=True)
    # Assert
    assert result["status"] in ("edited", "removed")


@pytest.mark.parametrize("change", CHANGES, ids=["edit", "remove"])
def test_the_switch_does_not_open_a_meeting(server, change):
    # Arrange
    server.events["m1"].update(FOREIGN["meeting"], extendedProperties={})
    # Act
    message = _refusal(lambda: change(server.client, unmarked=True))
    # Assert
    assert ("duration is not zero" in message, server.writes) == (True, [])


def test_a_new_milestone_can_be_corrected_without_the_switch(server):
    # Arrange
    server.events.clear()
    at = "2026-12-01T00:00:00Z"
    made = add_milestone("Work", "typo", at, client=server.client)["event_id"]
    # Act
    result = edit_milestone("Work", made, title="right", client=server.client)
    # Assert
    assert (result["status"], server.events[made]["summary"]) == ("edited", "right")
