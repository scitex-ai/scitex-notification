"""The one way this package hands a mail to an SMTP server: verified STARTTLS."""

from __future__ import annotations

import smtplib
import ssl
from email.utils import formatdate, getaddresses, make_msgid, parseaddr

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


def _sender_domain(from_addr: str) -> str:
    """The part after ``@`` of the sender's address."""
    return (parseaddr(from_addr)[1] or from_addr).rsplit("@", 1)[-1]


def _identify(msg, from_addr: str) -> None:
    """Give ``msg`` the ``Date`` and ``Message-ID`` it does not have yet.

    RFC 5322 requires ``Date``, and a mail without both is more easily taken for
    junk. The ID carries the sender's domain: the default of ``make_msgid`` would
    publish the name of this computer.
    """
    if not msg["Date"]:
        del msg["Date"]
        msg["Date"] = formatdate(localtime=True)
    if not msg["Message-ID"]:
        del msg["Message-ID"]
        msg["Message-ID"] = make_msgid(domain=_sender_domain(from_addr))


def _deliver(
    msg, to, from_addr, password, host, port, context=None, factory=None
) -> None:
    """Verified STARTTLS submission; login and envelope sender are the bare address.

    The certificate is always verified (a default context when none is given):
    an unverified STARTTLS would hand the SMTP password to any interceptor.
    ``Date`` and ``Message-ID`` are added when missing (:func:`_identify`).
    ``factory`` builds the transport (default ``smtplib.SMTP``).
    """
    recipients = _envelope_recipients(to)
    _identify(msg, from_addr)
    server = (factory or smtplib.SMTP)(host, port)
    # The greeting would otherwise publish the name of this computer.
    server.local_hostname = _sender_domain(from_addr)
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
