"""Email-to-FAX gateway and pdf-by-email against the local STARTTLS SMTP server.

``smtp_server`` (tests/scitex_notification/conftest.py) is a real SMTP
server on 127.0.0.1 that records one session; the client trusts exactly
its throwaway certificate, so verification stays on. Nothing leaves the host.
"""

import email
import email.policy

from scitex_notification import Profile
from scitex_notification._documents import (
    EmailGatewayFaxBackend,
    PdfEmailBackend,
    TransportProfile,
    send_document,
    send_fax,
)

GATEWAY = TransportProfile(
    name="gw", transport="fax", backend="email-gateway", smtp_profile="unused",
    gateway_domain="fax-gw.example.org", number_format="national",
    subject="FAX {job_id} ({pages}p)",
)  # fmt: skip
PDF_MAIL = TransportProfile(
    name="mail", transport="pdf", backend="email", smtp_profile="unused",
    subject="Document {job_id}",
)  # fmt: skip


def _smtp(port):
    return Profile(
        name="local", from_addr="fax@example.org", to="unused@example.org",
        smtp_host="127.0.0.1", smtp_port=port, password="local-test-only",
    )  # fmt: skip


def _sent(server):
    server.thread.join(timeout=10)
    return server.record, email.message_from_bytes(
        server.record["data"], policy=email.policy.default
    )


def _pdf_parts(message):
    return [p for p in message.walk() if p.get_content_type() == "application/pdf"]


def test_gateway_mails_the_number_at_the_gateway_domain(smtp_server, tmp_path):
    # Arrange
    backend = EmailGatewayFaxBackend(GATEWAY, smtp=_smtp(smtp_server.port),
                                     ssl_context=smtp_server.client_context)  # fmt: skip
    # Act
    send_fax("+81 3-1234-5678", text="hello", profile=GATEWAY, backend=backend,
             store_dir=tmp_path / "s", rate_limit_dir=tmp_path / "r")  # fmt: skip
    record, _ = _sent(smtp_server)
    # Assert
    assert record["envelope_to"] == "<0312345678@fax-gw.example.org>"


def test_gateway_attaches_the_exact_rendered_pdf(smtp_server, tmp_path):
    # Arrange
    backend = EmailGatewayFaxBackend(GATEWAY, smtp=_smtp(smtp_server.port),
                                     ssl_context=smtp_server.client_context)  # fmt: skip
    job = send_fax("03-1234-5678", text="hello", profile=GATEWAY, backend=backend,
                   store_dir=tmp_path / "s", rate_limit_dir=tmp_path / "r")  # fmt: skip
    # Act
    _, message = _sent(smtp_server)
    attached = [p.get_content() for p in _pdf_parts(message)]
    # Assert
    assert attached == [open(job["pdf_path"], "rb").read()]


def test_gateway_subject_carries_job_and_pages(smtp_server, tmp_path):
    # Arrange
    backend = EmailGatewayFaxBackend(GATEWAY, smtp=_smtp(smtp_server.port),
                                     ssl_context=smtp_server.client_context)  # fmt: skip
    job = send_fax("03-1234-5678", text="hello", profile=GATEWAY, backend=backend,
                   store_dir=tmp_path / "s", rate_limit_dir=tmp_path / "r")  # fmt: skip
    # Act
    _, message = _sent(smtp_server)
    # Assert
    assert str(message["Subject"]) == f"FAX {job['job_id']} (2p)"


def test_gateway_job_is_submitted_over_tls(smtp_server, tmp_path):
    # Arrange
    backend = EmailGatewayFaxBackend(GATEWAY, smtp=_smtp(smtp_server.port),
                                     ssl_context=smtp_server.client_context)  # fmt: skip
    # Act
    job = send_fax("03-1234-5678", text="hello", profile=GATEWAY, backend=backend,
                   store_dir=tmp_path / "s", rate_limit_dir=tmp_path / "r")  # fmt: skip
    record, _ = _sent(smtp_server)
    # Assert
    assert (job["status"], record.get("tls")) == ("submitted", True)


def test_pdf_by_email_goes_to_the_address(smtp_server, tmp_path):
    # Arrange
    backend = PdfEmailBackend(PDF_MAIL, smtp=_smtp(smtp_server.port),
                              ssl_context=smtp_server.client_context)  # fmt: skip
    # Act
    send_document("desk@example.org", text="hello", profile=PDF_MAIL,
                  backend=backend, store_dir=tmp_path / "s",
                  rate_limit_dir=tmp_path / "r")  # fmt: skip
    record, message = _sent(smtp_server)
    # Assert
    assert (record["envelope_to"], len(_pdf_parts(message))) == (
        "<desk@example.org>", 1)  # fmt: skip
