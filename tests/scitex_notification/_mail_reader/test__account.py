"""Account resolution and the password command (output never echoed)."""

from __future__ import annotations

import os
import sys

import pytest

from scitex_notification._mail_reader import (
    MailAccount,
    MailReadRefused,
    load_mail_account,
    resolve_password,
)

CONFIG = """
notification:
  mail_reader:
    default_account: operator
    accounts:
      operator:
        user: someone@example.org
        imap_host: imap.example.org
        password_command: [{py}, -c, "print('s3cret-value')"]
"""
_CLEARED = [
    "SCITEX_NOTIFICATION_MAIL_" + n
    for n in (
        "USER",
        "IMAP_HOST",
        "IMAP_PORT",
        "PASSWORD",
        "PASSWORD_COMMAND",
        "ACCOUNT",
    )
]


@pytest.fixture
def config_file(tmp_path):
    """Point SCITEX_NOTIFICATION_CONFIG at a real file; restore the environment after."""
    path = tmp_path / "config.yaml"
    path.write_text(CONFIG.format(py=sys.executable))
    saved = {k: os.environ.get(k) for k in ["SCITEX_NOTIFICATION_CONFIG", *_CLEARED]}
    for key in _CLEARED:
        os.environ.pop(key, None)
    os.environ["SCITEX_NOTIFICATION_CONFIG"] = str(path)
    yield path
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def _refusal_text(account) -> str:
    try:
        resolve_password(account)
    except MailReadRefused as exc:
        return str(exc)
    return "no refusal"


def test_default_account_comes_from_config(config_file):
    # Arrange
    name = None
    # Act
    account = load_mail_account(name)
    # Assert
    assert account.public() == {
        "account": "operator",
        "user": "someone@example.org",
        "host": "imap.example.org",
        "port": 993,
    }


def test_password_command_stdout_is_the_password(config_file):
    # Arrange
    account = load_mail_account()
    # Act
    password = resolve_password(account)
    # Assert
    assert password == "s3cret-value"


def test_account_repr_never_shows_password():
    # Arrange
    account = MailAccount(name="x", user="u@example.org", host="h", password="hunter2")
    # Act
    text = repr(account)
    # Assert
    assert "hunter2" not in text


def test_failing_password_command_error_hides_its_output():
    # Arrange
    account = MailAccount(
        name="x",
        user="u@example.org",
        host="h",
        password_command=(
            sys.executable,
            "-c",
            "import sys; print('leak-me'); sys.exit(3)",
        ),
    )
    # Act
    message = _refusal_text(account)
    # Assert
    assert message == "password command rejected (exit 3)"


def test_unknown_account_is_refused(config_file):
    # Arrange
    name = "nobody"
    # Act
    call = lambda: load_mail_account(name)  # noqa: E731
    # Assert
    with pytest.raises(MailReadRefused):
        call()
