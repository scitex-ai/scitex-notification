"""Tests for the reusable agent-update notice sender."""

from __future__ import annotations

import argparse
import json

import pytest

from scripts.send_agent_update import build_notice, main, send_notice


def _args(**overrides):
    values = {
        "title": "takeover update",
        "agent": "paper-scitex-clew",
        "kind": None,
        "question": [],
        "done": [],
        "running": [],
        "host": "compute-02",
        "ref": [],
    }
    values.update(overrides)
    return argparse.Namespace(**values)


def test_kind_is_derived_from_content():
    # Arrange / Act
    needs = build_notice(_args(question=['{"text":"push?", "options":["yes","no"], "recommend":"yes"}']))
    done = build_notice(_args(done=["tests green"]))
    fyi = build_notice(_args())
    # Assert
    assert (needs["kind"], done["kind"], fyi["kind"]) == ("NEEDS-YOU", "DONE", "FYI")
    assert needs["questions"][0]["text"] == "push?"
    assert needs["meta"] == {"agent": "paper-scitex-clew", "host": "compute-02", "refs": []}


def test_explicit_kind_and_bad_question():
    # Arrange / Act / Assert
    assert build_notice(_args(kind="STOPPED"))["kind"] == "STOPPED"
    with pytest.raises(ValueError, match="must be JSON"):
        build_notice(_args(question=["not json"]))
    with pytest.raises(ValueError, match="text field"):
        build_notice(_args(question=['{"options": ["yes", "no"]}']))


def test_send_notice_passes_identity_event_and_notice_file(tmp_path, monkeypatch):
    # Arrange: a fake client records argv and checks the composed notice
    calls = []
    fake = tmp_path / "send.sh"

    def fake_run(command, **kwargs):
        calls.append(command)
        notice = json.loads(open(command[command.index("--notice-file") + 1]).read())
        assert notice["kind"] == "NEEDS-YOU"
        return type("Result", (), {"returncode": 0, "stdout": '{"status":"smtp_accepted"}', "stderr": ""})()

    fake.write_text("#!/bin/sh\nexit 0\n")
    monkeypatch.setattr("scripts.send_agent_update.subprocess.run", fake_run)
    data = build_notice(
        _args(question=['{"text":"push?", "options":["yes","no"], "recommend":"yes"}'])
    )
    # Act
    code, output = send_notice(
        data, event_id="agent:takeover:1", send_script=fake, out=tmp_path / "n.json", dry_run=True
    )
    # Assert
    assert code == 0 and "smtp_accepted" in output
    assert calls[0][0] == str(fake)
    assert calls[0][calls[0].index("--agent") + 1] == "paper-scitex-clew"
    assert calls[0][calls[0].index("--event-id") + 1] == "agent:takeover:1"
    assert "--dry-run" in calls[0]
    assert (tmp_path / "n.json").stat().st_mode & 0o777 == 0o600


def test_main_refuses_missing_agent_and_missing_client(tmp_path, capsys):
    # Arrange / Act
    code_no_agent = main(["--title", "x", "--event-id", "e", "--agent", ""])
    missing = main(
        [
            "--title", "x", "--event-id", "e", "--agent", "w1",
            "--send-script", str(tmp_path / "absent.sh"),
        ]
    )
    # Assert: read once, because capsys.readouterr() clears the buffers
    errors = capsys.readouterr().err
    assert code_no_agent == 2 and "SCITEX_CARDS_AGENT_ID" in errors
    assert missing == 2 and "not installed" in errors
