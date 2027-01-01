"""Every way to send ends here: verified server, one Date, one Message-ID.

The mails go to a small invented server on 127.0.0.1; nothing leaves the computer.
"""

from __future__ import annotations

import asyncio
import email
import email.policy
import os
import re
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText

import pytest


def _send_to(server, **options):
    from scitex_notification import send_gmail

    options.setdefault("smtp_server", "127.0.0.1")
    result = send_gmail(
        "sender@example.invalid",
        "synthetic-password",
        "recipient@example.invalid",
        "Finished",
        "Body",
        verbose=False,
        smtp_port=server.port,
        **options,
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


FROM = "sender@example.org"
TO = "recipient@example.net"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
PDF = b"%PDF-1.7\n" + b"0" * 32


def _send_email(server, tmp_path, **options):
    from scitex_notification import send_email

    send_email(
        TO, "Finished", "Body", from_addr=FROM, password="local-test-only",
        smtp_host="127.0.0.1", smtp_port=server.port,
        ssl_context=server.client_context, **options,
    )  # fmt: skip


def _files(tmp_path):
    (tmp_path / "plot.png").write_bytes(PNG)
    (tmp_path / "report.pdf").write_bytes(PDF)
    return [tmp_path / "plot.png", tmp_path / "report.pdf"]


def _with_html(server, tmp_path):
    _send_email(server, tmp_path, html_body="<p>Body</p>")


def _with_files(server, tmp_path):
    _send_email(server, tmp_path, attachments=_files(tmp_path))


def _with_html_and_files(server, tmp_path):
    _send_email(server, tmp_path, html_body="<p>Body</p>", attachments=_files(tmp_path))


def _as_reply_with_tag(server, tmp_path):
    _send_email(
        server, tmp_path, in_reply_to="<parent@example.net>",
        from_name="Worker", header_from="sender+worker@example.org",
    )  # fmt: skip


def _profile(server):
    from scitex_notification import Profile

    return Profile(
        name="local", from_addr=FROM, to=TO, smtp_host="127.0.0.1",
        smtp_port=server.port, password="local-test-only",
    )  # fmt: skip


def _with_profile(server, tmp_path, **options):
    from scitex_notification import send_with_profile

    send_with_profile(
        _profile(server),
        "Finished",
        "Body",
        ssl_context=server.client_context,
        **options,
    )


def _as_agent_update(server, tmp_path):
    """As ``send-agent-update`` sends: by profile, with a Message-ID of its own."""
    _with_profile(server, tmp_path, message_id="<update-1@example.org>")


def _as_fax_mail(server, tmp_path):
    from scitex_notification._documents import TransportProfile
    from scitex_notification._documents._fax_backends import mail_pdf

    transport = TransportProfile(
        name="mail", transport="pdf", backend="email", smtp_profile="unused",
        subject="Document {job_id}",
    )  # fmt: skip
    mail_pdf(
        TO, PDF, profile=transport, values={"job_id": "j1", "transport": "pdf"},
        smtp=_profile(server), ssl_context=server.client_context,
    )  # fmt: skip


def _with_send_gmail(server, tmp_path):
    from scitex_notification import send_gmail

    send_gmail(
        FROM, "local-test-only", TO, "Finished", "Body", verbose=False,
        cc="copy@example.net", attachment_paths=[str(p) for p in _files(tmp_path)],
        smtp_server="127.0.0.1", smtp_port=server.port,
        ssl_context=server.client_context,
    )  # fmt: skip


def _with_environment(server, tmp_path, send):
    """Run ``send`` with the local server and its certificate from the environment."""
    saved = dict(os.environ)
    for name in [n for n in os.environ if "EMAIL" in n]:
        del os.environ[name]
    for prefix in ("SCITEX_NOTIFICATION_EMAIL_", "SCITEX_EMAIL_"):
        os.environ[prefix + "PASSWORD"] = "local-test-only"
    os.environ.update(
        SCITEX_NOTIFICATION_EMAIL_FROM=FROM,
        SCITEX_NOTIFICATION_EMAIL_SMTP_HOST="127.0.0.1",
        SCITEX_NOTIFICATION_EMAIL_SMTP_PORT=str(server.port),
        SCITEX_EMAIL_AGENT=FROM,
        SCITEX_SCHOLAR_FROM_EMAIL_SMTP_SERVER="127.0.0.1",
        SCITEX_SCHOLAR_FROM_EMAIL_SMTP_PORT=str(server.port),
        SSL_CERT_FILE=str(tmp_path / "cert.pem"),  # made by the smtp_server fixture
    )
    try:
        send()
    finally:
        os.environ.clear()
        os.environ.update(saved)


def _with_the_backend(server, tmp_path):
    from scitex_notification._backends._email import EmailBackend

    _with_environment(
        server, tmp_path, lambda: asyncio.run(EmailBackend(TO).send("Body"))
    )


def _with_notify(server, tmp_path):
    from scitex_notification import notify

    _with_environment(
        server, tmp_path, lambda: notify("Finished", "Body", recipient_email=TO)
    )


WAYS = {
    "plain": _send_email,
    "html": _with_html,
    "files": _with_files,
    "html and files": _with_html_and_files,
    "reply with tag": _as_reply_with_tag,
    "profile": _with_profile,
    "agent update": _as_agent_update,
    "pdf by mail": _as_fax_mail,
    "send_gmail": _with_send_gmail,
    "backend": _with_the_backend,
    "notify": _with_notify,
}


def _received(server):
    server.thread.join(timeout=10)
    return email.message_from_bytes(server.record["data"], policy=email.policy.default)


@pytest.mark.parametrize("way", WAYS)
def test_every_way_sends_one_date_and_one_message_id(smtp_server, tmp_path, way):
    # Arrange
    names = ("Date", "Message-ID")
    # Act
    WAYS[way](smtp_server, tmp_path)
    mail = _received(smtp_server)
    # Assert
    assert [len(mail.get_all(name, [])) for name in names] == [1, 1]


@pytest.mark.parametrize("way", WAYS)
def test_the_message_id_has_the_domain_of_the_sender(smtp_server, tmp_path, way):
    # Arrange
    expected = r"<[^<>\s@]+@example\.org>"
    # Act
    WAYS[way](smtp_server, tmp_path)
    message_id = str(_received(smtp_server)["Message-ID"])
    # Assert
    assert re.fullmatch(expected, message_id)


@pytest.mark.parametrize("way", WAYS)
def test_the_greeting_names_the_domain_of_the_sender(smtp_server, tmp_path, way):
    # Arrange: one greeting before STARTTLS and one after it
    expected = ["example.org", "example.org"]
    # Act
    WAYS[way](smtp_server, tmp_path)
    smtp_server.thread.join(timeout=10)
    # Assert
    assert smtp_server.record["greetings"] == expected


def test_the_date_is_the_present_time_with_its_zone(smtp_server, tmp_path):
    # Arrange
    before = datetime.now(timezone.utc) - timedelta(seconds=1)
    # Act
    _send_email(smtp_server, tmp_path)
    sent = _received(smtp_server)["Date"].datetime
    # Assert: comparing works only when the header names a zone
    assert before <= sent <= datetime.now(timezone.utc) + timedelta(seconds=1)


def test_a_message_id_of_the_caller_stays(smtp_server, tmp_path):
    # Arrange
    mine = "<my-own-1@example.com>"
    # Act
    _send_email(smtp_server, tmp_path, message_id=mine)
    # Assert
    assert _received(smtp_server).get_all("Message-ID") == [mine]


def test_a_date_of_the_caller_stays(smtp_server):
    # Arrange
    from scitex_notification._backends._smtp import _deliver

    mine = "Fri, 01 Jan 2027 09:00:00 +0900"
    message = MIMEText("Body")
    message["Date"] = mine
    # Act
    _deliver(
        message, TO, FROM, "", "127.0.0.1", smtp_server.port, smtp_server.client_context
    )
    # Assert
    assert _received(smtp_server).get_all("Date") == [mine]


def test_two_mails_have_different_message_ids():
    # Arrange
    from scitex_notification._backends._smtp import _identify

    first, second = MIMEText("Body"), MIMEText("Body")
    # Act
    _identify(first, FROM)
    _identify(second, FROM)
    # Assert
    assert first["Message-ID"] != second["Message-ID"]
