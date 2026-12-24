"""`scitex-notification mail-moves apply` on the loopback server."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from scitex_notification._cli._main import cli
from tests.scitex_notification._mail_moves.test__move import (  # noqa: F401
    FROM,
    TO,
    counts,
    server,
    validity,
)

HEAD = "raw_folder,uidvalidity,uid,tag\n"


@pytest.fixture
def env(server, tmp_path):  # noqa: F811
    (host, port), state = server
    return (
        {
            "SCITEX_NOTIFICATION_MOVES_USER": "me@example.org",
            "SCITEX_NOTIFICATION_MOVES_PASSWORD": "unique-secret-value",
            "SCITEX_NOTIFICATION_MOVES_IMAP_HOST": host,
            "SCITEX_NOTIFICATION_MOVES_IMAP_PORT": str(port),
            "SCITEX_NOTIFICATION_MOVES_IMAP_TLS": "0",
            "SCITEX_NOTIFICATION_MOVES_SOURCE": FROM,
            "SCITEX_NOTIFICATION_MOVES_DESTINATION": TO,
            "SCITEX_NOTIFICATION_MOVES_LOG": str(tmp_path / "log" / "moves.jsonl"),
        },
        state,
        tmp_path,
        validity((host, port)),
    )


def invoke(env, rows, *args):
    plan = env[2] / "plan.csv"
    lines = [f"{f},{env[3]},{uid},{tag}\n" for f, uid, tag in rows]
    plan.write_text(HEAD + "".join(lines), encoding="utf-8")
    return CliRunner().invoke(cli, ["mail-moves", "apply", str(plan), *args], env=env[0])


def test_without_yes_nothing_moves(env):
    # Arrange
    before = counts(env[1])
    # Act
    result = invoke(env, [(FROM, 1, "move")])
    # Assert
    assert (counts(env[1]), "would move (dry run): 1" in result.output) == (before, True)


def test_yes_moves_what_is_marked(env):
    # Arrange
    rows = [(FROM, 1, "move"), (FROM, 2, ""), (FROM, 3, "move")]
    # Act
    result = invoke(env, rows, "--yes", "--json")
    # Assert
    payload = json.loads(result.output)
    assert (payload["success"], payload["moved"], counts(env[1])) == (True, 2, (2, 3))


@pytest.mark.parametrize(
    "rows",
    [
        [("INBOX", 1, "move")],
        [(FROM + "/sub", 1, "move")],
        [(FROM, 1, "delete")],
        [(FROM, "1:*", "move")],
        [(FROM, 1, "")],
    ],
)
def test_a_plan_outside_the_limits_is_refused(env, rows):
    # Arrange
    before = counts(env[1])
    # Act
    result = invoke(env, rows, "--yes")
    # Assert
    assert (result.exit_code, counts(env[1])) == (2, before)


def test_the_password_is_never_printed(env):
    # Arrange
    # Act
    result = invoke(env, [(FROM, 1, "move")], "--yes")
    # Assert
    assert "unique-secret-value" not in result.output


# EOF
