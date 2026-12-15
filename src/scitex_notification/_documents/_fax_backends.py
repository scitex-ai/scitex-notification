#!/usr/bin/env python3
"""Backends shared by both transports (dry run, email) and the FAX gateway."""

from __future__ import annotations

import ssl
from typing import Optional

from .._attachments import make_attachment
from .._backends._email import _send_email
from .._profiles import Profile, get_profile
from ._config import TransportProfile
from ._numbers import FaxNumber
from ._types import BaseDocumentBackend, DocumentError, Submission

__all__ = [
    "DryRunBackend",
    "EmailGatewayFaxBackend",
    "gateway_address",
    "mail_pdf",
]


class DryRunBackend(BaseDocumentBackend):
    """Renders and records the job; sends nothing."""

    name = "dry-run"

    def submit(self, to, pdf: bytes, *, job_id: str, pages: int = 0) -> Submission:
        return Submission(status="dry_run", detail={"bytes": len(pdf)})


def mail_pdf(
    address: str,
    pdf: bytes,
    *,
    profile: TransportProfile,
    values: dict,
    smtp: Optional[Profile] = None,
    ssl_context: Optional[ssl.SSLContext] = None,
) -> dict:
    """Mail ``pdf`` to ``address`` over the verified-STARTTLS SMTP path.

    Sender, SMTP server and credential come from the email profile named by
    ``profile.smtp_profile`` (its ``TO`` is not used). Subject and body are
    the profile's templates filled with ``values``.
    """
    smtp = smtp or get_profile(profile.smtp_profile)
    try:
        subject = profile.subject.format(**values)
        body = (profile.body or "{transport} {job_id}").format(**values)
    except (KeyError, IndexError) as exc:
        raise DocumentError(f"subject/body template has an unknown field: {exc}")
    _send_email(
        address,
        subject,
        body + "\n",
        env_fallback=False,
        from_addr=smtp.from_addr,
        from_name=smtp.from_name,
        password=smtp.password,
        smtp_host=smtp.smtp_host,
        smtp_port=smtp.smtp_port,
        ssl_context=ssl_context,
        attachments=[make_attachment(f"{values['job_id']}.pdf", pdf)],
    )
    return {"address": address, "smtp_from": smtp.from_addr, "subject": subject}


def gateway_address(to: FaxNumber, profile: TransportProfile) -> str:
    """``<number>@<gateway domain>`` in the number format the gateway expects."""
    if not profile.gateway_domain:
        raise DocumentError(f"profile {profile.name!r} has no gateway domain")
    return f"{to.format(profile.number_format)}@{profile.gateway_domain}"


class EmailGatewayFaxBackend(BaseDocumentBackend):
    """Internet FAX through an email gateway: the PDF is mailed to
    ``<number>@<domain>``. The gateway reports the result by mail, so the
    job stays ``submitted``.
    """

    name = "email-gateway"

    def __init__(
        self,
        profile: TransportProfile,
        smtp: Optional[Profile] = None,
        ssl_context: Optional[ssl.SSLContext] = None,
    ):
        self.profile = profile
        self.smtp = smtp
        self.ssl_context = ssl_context

    def submit(self, to, pdf: bytes, *, job_id: str, pages: int = 0) -> Submission:
        address = gateway_address(to, self.profile)
        values = {"job_id": job_id, "pages": pages, "number": to.e164,
                  "transport": "FAX"}  # fmt: skip
        detail = mail_pdf(
            address, pdf, profile=self.profile, values=values, smtp=self.smtp,
            ssl_context=self.ssl_context,
        )  # fmt: skip
        return Submission(status="submitted", detail=detail)


# EOF
