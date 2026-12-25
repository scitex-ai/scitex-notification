"""The one way this package hands a mail to an SMTP server: verified STARTTLS."""

from __future__ import annotations

import smtplib
import ssl
from email.utils import getaddresses

import scitex_logging as slogging

log = slogging.getLogger(__name__)


def _envelope_recipients(to: str) -> list[str]:
    """One envelope address per recipient in a ``To`` string.

    ``to`` may list several recipients (``"a@x.org, Name <b@x.org>"``), as the
    ``To`` header does. Passed whole as one RCPT it is a single malformed
    address that a real server rejects, so split it the way the header is read.
    """
    addresses = [addr for _name, addr in getaddresses([to]) if addr]
    if not addresses:
        raise ValueError("no recipient address in 'to'")
    return addresses


def _deliver(
    msg, to, from_addr, password, host, port, context=None, factory=None
) -> None:
    """Verified STARTTLS submission; login and envelope sender are the bare address.

    The certificate is always verified (a default context when none is given):
    an unverified STARTTLS would hand the SMTP password to any interceptor.
    ``factory`` builds the transport (default ``smtplib.SMTP``).
    """
    recipients = _envelope_recipients(to)
    server = (factory or smtplib.SMTP)(host, port)
    try:
        server.starttls(context=context or ssl.create_default_context())
        if password:
            server.login(from_addr, password)
        server.send_message(msg, from_addr=from_addr, to_addrs=recipients)
        try:
            server.quit()
        except Exception as e:
            # The server already accepted the mail: do not report a failure.
            log.warning(f"Email was sent; closing the connection failed: {e}")
    finally:
        server.close()
