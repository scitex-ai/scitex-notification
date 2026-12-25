"""No password goes to a mail server whose certificate does not verify."""

from __future__ import annotations

import os

import pytest


def _send_to(server, **options):
    from scitex_notification import send_gmail

    options.setdefault("smtp_server", "127.0.0.1")
    result = send_gmail(
        "sender@example.invalid", "synthetic-password", "recipient@example.invalid",
        "Finished", "Body", verbose=False, smtp_port=server.port, **options,
    )
    server.thread.join(timeout=10)
    return result, "login" in server.record


def test_send_gmail_refuses_a_self_signed_server_before_the_login(smtp_server):
    # Arrange
    server = smtp_server
    # Act
    outcome = _send_to(server)
    # Assert
    assert outcome == (False, False)


def test_send_gmail_refuses_a_wrong_host_name_before_the_login(smtp_server):
    """127.1 reaches the same server, but its certificate does not name it."""
    # Arrange
    trusted = smtp_server.client_context
    # Act
    outcome = _send_to(smtp_server, smtp_server="127.1", ssl_context=trusted)
    # Assert
    assert outcome == (False, False)


def test_send_gmail_logs_in_when_the_certificate_verifies(smtp_server):
    """Local loopback server that trusts exactly the throwaway CA."""
    # Arrange
    trusted = smtp_server.client_context
    # Act
    outcome = _send_to(smtp_server, ssl_context=trusted)
    # Assert
    assert outcome == (True, True)


@pytest.fixture
def mail_environment(smtp_server):
    """notify() configured for the local server only; restored afterwards."""
    saved = dict(os.environ)
    for name in [n for n in os.environ if "EMAIL" in n]:
        del os.environ[name]
    os.environ.update(
        SCITEX_EMAIL_AGENT="sender@example.invalid",
        SCITEX_EMAIL_PASSWORD="synthetic-password",
        SCITEX_SCHOLAR_FROM_EMAIL_SMTP_SERVER="127.0.0.1",
        SCITEX_SCHOLAR_FROM_EMAIL_SMTP_PORT=str(smtp_server.port),
    )
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def test_notify_refuses_a_self_signed_server_before_the_login(
    smtp_server, mail_environment
):
    # Arrange
    from scitex_notification import notify

    # Act
    result = notify("Finished", recipient_email="recipient@example.invalid")
    smtp_server.thread.join(timeout=10)
    # Assert
    assert (result, "login" in smtp_server.record) == (False, False)
