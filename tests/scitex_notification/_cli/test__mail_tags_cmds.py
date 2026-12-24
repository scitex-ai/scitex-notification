"""`scitex-notification mail-tags add|remove` on the loopback server."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from scitex_notification._cli._main import cli
from tests.scitex_notification._mail_tags.test__tag import (  # noqa: F401
    CASE,
    TAG,
    flags,
    server,
)

HEAD = "folder,raw_folder,uid,subject,tag\n"


@pytest.fixture
def env(server, tmp_path):  # noqa: F811
    (host, port), state = server
    return (
        {
            "SCITEX_NOTIFICATION_TAGS_USER": "me@example.org",
            "SCITEX_NOTIFICATION_TAGS_PASSWORD": "unique-secret-value",
            "SCITEX_NOTIFICATION_TAGS_IMAP_HOST": host,
            "SCITEX_NOTIFICATION_TAGS_IMAP_PORT": str(port),
            "SCITEX_NOTIFICATION_TAGS_IMAP_TLS": "0",
            "SCITEX_NOTIFICATION_TAGS_ROOT": "INBOX/KKJ",
            "SCITEX_NOTIFICATION_TAGS_ALLOWED": f"{TAG} kkj_done",
            "SCITEX_NOTIFICATION_TAGS_LOG": str(tmp_path / "log" / "tags.jsonl"),
        },
        state,
        tmp_path,
    )


def invoke(env, command, rows, *args):
    plan = env[2] / "plan.csv"
    plan.write_text(HEAD + "".join(rows), encoding="utf-8")
    return CliRunner().invoke(cli, ["mail-tags", command, str(plan), *args], env=env[0])


def row(uid, tag, folder=CASE):
    return f"x,{folder},{uid},subject,{tag}\n"


def test_without_yes_nothing_is_tagged(env):
    # Arrange
    before = flags(env[1])
    # Act
    result = invoke(env, "add", [row(1, TAG)])
    # Assert
    assert (flags(env[1]), "total to change (dry run): 1" in result.output) == (
        before,
        True,
    )


def test_yes_tags_each_mail_as_the_plan_says(env):
    # Arrange
    rows = [row(1, TAG), row(2, "kkj_done"), row(3, "")]
    # Act
    result = invoke(env, "add", rows, "--yes", "--json")
    # Assert
    after = flags(env[1])
    assert (json.loads(result.output)["success"], after[1], "kkj_done" in after[2]) == (
        True,
        {TAG},
        True,
    )


def test_limit_counts_over_all_folders(env):
    # Arrange
    rows = [row(1, TAG), row(2, "kkj_done")]
    # Act
    invoke(env, "add", rows, "--yes", "--limit", "1")
    # Assert
    assert sum(bool(f & {TAG, "kkj_done"}) for u, f in flags(env[1]).items() if u < 3) == 1


def test_remove_takes_them_off_again(env):
    # Arrange
    before = flags(env[1])
    invoke(env, "add", [row(1, TAG)], "--yes")
    # Act
    invoke(env, "remove", [row(1, TAG)], "--yes")
    # Assert
    assert flags(env[1]) == before


@pytest.mark.parametrize(
    "bad",
    [
        row(1, TAG, "INBOX"),
        row(1, TAG, "INBOX/KKJother"),
        row(1, TAG, "Trash"),
        row(1, "kkj_nict"),
        row(1, "\\Deleted"),
        row("1:*", TAG),
        row("", TAG),
        row(1, TAG) + row(1, "kkj_done"),
    ],
)
def test_a_plan_outside_the_limits_is_refused_whole(env, bad):
    # Arrange / Act
    result = invoke(env, "add", [row(2, TAG), bad], "--yes")
    # Assert
    assert (result.exit_code, env[1].commands) == (2, [])


def test_the_password_is_never_printed(env):
    # Arrange / Act
    result = invoke(env, "add", [row(1, TAG)], "--yes")
    # Assert
    assert "unique-secret-value" not in result.output


# EOF
