#!/usr/bin/env python3
# Timestamp: "2026-01-13 (ywatanabe)"
# File: /home/ywatanabe/proj/scitex-notification/src/scitex_notification/_backends/_email.py

"""Email notification backend."""

from __future__ import annotations

import asyncio
import os
import re
import smtplib
import ssl
from datetime import datetime
from email.mime.application import MIMEApplication
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, getaddresses
from typing import Optional, Sequence, Union

from .._attachments import check_attachments, embed_images
from ._reply_threading import reply_headers
from ._types import BaseNotifyBackend, NotifyLevel, NotifyResult


def _getenv_email(*names: str) -> Optional[str]:
    """Return the first non-empty value found among the given env var names."""
    for name in names:
        val = os.getenv(name)
        if val:
            return val
    return None


_MESSAGE_ID = re.compile(r"^<[^<>\s@]+@[^<>\s@]+>$")


_HEADER_FROM = re.compile(r"([A-Za-z0-9._-]+)\+[A-Za-z0-9._-]+@([A-Za-z0-9.-]+)")


def _check_header_from(header_from: str, from_addr: str) -> None:
    """``header_from`` may only be a ``+tag`` variant of the sending mailbox."""
    match = _HEADER_FROM.fullmatch(header_from)
    if not match or f"{match[1]}@{match[2]}".lower() != from_addr.lower():
        raise ValueError(
            "header_from must be a '+tag' variant of from_addr, "
            "e.g. agent+worker-1@example.org for agent@example.org"
        )


def _build_message(
    to: str,
    subject: str,
    body: str,
    from_addr: str,
    message_id: Optional[str] = None,
    from_name: Optional[str] = None,
    html_body: Optional[str] = None,
    attachments: Optional[Sequence] = None,
    in_reply_to: Optional[str] = None,
    references: Optional[Union[str, Sequence[str]]] = None,
    header_from: Optional[str] = None,
):
    """Build the plain-text message, optionally with a caller-chosen Message-ID.

    ``in_reply_to`` (the parent's ``<local@domain>`` Message-ID) and
    ``references`` (the parent's chain) make the message a reply, so mail
    clients show it in the same conversation; see
    :func:`~scitex_notification.reply_headers`. Pair it with
    :func:`~scitex_notification.reply_subject` for the subject.

    A caller-chosen Message-ID lets the sender later match replies by their
    ``In-Reply-To`` / ``References`` headers. Without one the submission
    server assigns an ID the caller never learns.

    ``from_name`` sets the display name of the ``From`` header
    (``"Name" <addr>``; non-ASCII names are RFC 2047 encoded). It never
    changes the address itself, which stays ``from_addr``.

    ``html_body`` adds an HTML rendering of the same content: the message
    becomes ``multipart/alternative`` with the plain text first, so clients
    that prefer plain text (and every reply quote) still use ``body``.

    ``attachments`` (paths or :class:`~scitex_notification.Attachment`) are
    checked by :func:`~scitex_notification.check_attachments` first. Images
    are embedded in the HTML part by ``Content-ID`` (``multipart/related``),
    so mail apps such as iPhone Mail show them in the message; without an
    HTML part they are sent as inline image parts. PDFs are ordinary
    attachments (``multipart/mixed``). The plain-text part is never changed.
    """
    if message_id is not None and not _MESSAGE_ID.match(message_id):
        raise ValueError("message_id must look like <local@domain>")
    threading = reply_headers(in_reply_to, references)
    if header_from is not None:
        _check_header_from(header_from, from_addr)
    if from_name is not None and any(c in from_name for c in "\r\n"):
        raise ValueError("from_name must be a single line (no CR/LF)")
    if html_body is not None and not html_body.strip():
        raise ValueError("html_body is empty; omit it for a plain-text message")
    checked = check_attachments(attachments) if attachments else []
    images = [a for a in checked if a.inline]
    files = [a for a in checked if not a.inline]
    if html_body is not None and images:
        html_body = embed_images(html_body, images)
    # Canonical nesting, which every client renders (Thunderbird included):
    #   multipart/mixed
    #     multipart/alternative
    #       text/plain
    #       multipart/related      (only with inline images)
    #         text/html
    #         image/* (inline, by Content-ID)
    #     application/pdf          (Content-Disposition: attachment; filename)
    # Files are never put inside alternative or related, where some clients
    # (Thunderbird among them) do not list them as attachments.
    if html_body is None:
        msg = MIMEText(body)
    else:
        html_part = MIMEText(html_body, "html")
        if images:
            related = MIMEMultipart("related", type="text/html")
            related.attach(html_part)
            for image in images:
                related.attach(_image_part(image))
            html_part = related
            images = []
        msg = MIMEMultipart("alternative")
        msg.attach(MIMEText(body))
        msg.attach(html_part)
    if images or files:
        mixed = MIMEMultipart("mixed")
        mixed.attach(msg)
        for image in images:
            mixed.attach(_image_part(image))
        for attachment in files:
            mixed.attach(_file_part(attachment))
        msg = mixed
    msg["Subject"] = subject
    shown = header_from or from_addr
    msg["From"] = formataddr((from_name, shown)) if from_name else shown
    if header_from is not None:
        msg["Reply-To"] = from_addr
    msg["To"] = to
    if message_id is not None:
        msg["Message-ID"] = message_id
    for name, value in threading.items():
        msg[name] = value
    return msg


def _name_param(filename: str):
    """A header parameter value; non-ASCII names use RFC 2231 (``filename*=``)."""
    try:
        filename.encode("ascii")
    except UnicodeEncodeError:
        return ("utf-8", "", filename)
    return filename


def _named(part, disposition: str, filename: str):
    """Set Content-Disposition and the Content-Type ``name`` (older clients read it)."""
    part.add_header("Content-Disposition", disposition, filename=_name_param(filename))
    part.set_param("name", _name_param(filename))
    return part


def _image_part(attachment):
    """Inline image part, referenced from the HTML as ``cid:<content_id>``."""
    part = MIMEImage(attachment.data, _subtype=attachment.content_type.split("/")[1])
    part.add_header("Content-ID", f"<{attachment.content_id}>")
    return _named(part, "inline", attachment.filename)


def _file_part(attachment):
    """Ordinary attachment part (PDF), always ``Content-Disposition: attachment``."""
    part = MIMEApplication(
        attachment.data, _subtype=attachment.content_type.split("/")[1]
    )
    return _named(part, "attachment", attachment.filename)


def _send_email(
    to: str,
    subject: str,
    body: str,
    from_addr: Optional[str] = None,
    password: Optional[str] = None,
    smtp_host: Optional[str] = None,
    smtp_port: Optional[int] = None,
    message_id: Optional[str] = None,
    from_name: Optional[str] = None,
    env_fallback: bool = True,
    ssl_context: Optional[ssl.SSLContext] = None,
    html_body: Optional[str] = None,
    attachments: Optional[Sequence] = None,
    in_reply_to: Optional[str] = None,
    references: Optional[Union[str, Sequence[str]]] = None,
    header_from: Optional[str] = None,
) -> None:
    """Send an email via SMTP using stdlib only.

    Parameters
    ----------
    to : str
        Recipient email address.
    subject : str
        Email subject line.
    body : str
        Plain-text email body.
    from_addr : str, optional
        Sender address. Falls back to SCITEX_NOTIFICATION_EMAIL_FROM /
        SCITEX_SCHOLAR_EMAIL_NOREPLY / SCITEX_EMAIL_NOREPLY / SCITEX_EMAIL_AGENT.
    password : str, optional
        SMTP password. Falls back to SCITEX_NOTIFICATION_EMAIL_PASSWORD /
        SCITEX_SCHOLAR_EMAIL_PASSWORD / SCITEX_EMAIL_PASSWORD.
    smtp_host : str, optional
        SMTP host. Falls back to SCITEX_NOTIFICATION_EMAIL_SMTP_HOST
        (default: smtp.gmail.com).
    smtp_port : int, optional
        SMTP port. Falls back to SCITEX_NOTIFICATION_EMAIL_SMTP_PORT
        (default: 587).
    message_id : str, optional
        Explicit ``Message-ID`` header (``<local@domain>``), so replies can be
        threaded back to this message. Omitted: the server assigns one.
    from_name : str, optional
        Display name for the ``From`` header (``"Name" <from_addr>``). The
        SMTP login and the envelope sender stay the bare address. CR/LF is
        rejected with ``ValueError``.
    html_body : str, optional
        HTML rendering of ``body``; sent as a ``multipart/alternative`` part
        after the plain text. Omitted: a single text/plain message.
    attachments : sequence, optional
        Paths or :class:`~scitex_notification.Attachment` objects: PNG, JPEG
        and WebP images (shown inline in the HTML part via ``Content-ID``)
        and PDFs (attached). Checked before any SMTP traffic: at most 8
        files, 10 MiB each, 20 MiB in total, type sniffed from the bytes
        and matching the extension, filenames sanitised. A violation raises
        :class:`~scitex_notification.AttachmentError`.
    in_reply_to, references : optional
        Make the message a reply: ``In-Reply-To`` is the parent Message-ID,
        ``References`` the parent's chain followed by the parent. Invalid
        IDs raise ``ValueError`` before any SMTP traffic.
    env_fallback : bool
        ``False`` uses exactly the given values and never consults the env
        chains below (a profile must not borrow another identity's password);
        ``from_addr`` and ``smtp_host`` are then required, and no password
        means no SMTP login.
    ssl_context : ssl.SSLContext, optional
        Context for STARTTLS. Default: ``ssl.create_default_context()``, which
        verifies the server certificate and host name against the system CA
        store, so the password is never sent to an unverified server. Pass a
        context with your own CA for a private relay.
    """
    if not env_fallback:
        if not from_addr or not smtp_host:
            raise ValueError(
                "from_addr and smtp_host are required without env fallback"
            )
        msg = _build_message(
            to,
            subject,
            body,
            from_addr,
            message_id,
            from_name,
            html_body,
            attachments,
            in_reply_to=in_reply_to,
            references=references,
        )
        _deliver(msg, to, from_addr, password, smtp_host, smtp_port or 587, ssl_context)
        return

    resolved_from = (
        from_addr
        or _getenv_email(
            "SCITEX_NOTIFICATION_EMAIL_FROM",
            "SCITEX_SCHOLAR_EMAIL_NOREPLY",
            "SCITEX_SCHOLAR_FROM_EMAIL_ADDRESS",
            "SCITEX_EMAIL_NOREPLY",
            "SCITEX_EMAIL_AGENT",
        )
        or "no-reply@scitex.ai"
    )

    resolved_password = (
        password
        or _getenv_email(
            "SCITEX_NOTIFICATION_EMAIL_PASSWORD",
            "SCITEX_SCHOLAR_EMAIL_PASSWORD",
            "SCITEX_SCHOLAR_FROM_EMAIL_PASSWORD",
            "SCITEX_EMAIL_PASSWORD",
        )
        or ""
    )

    resolved_host = (
        smtp_host
        or _getenv_email(
            "SCITEX_NOTIFICATION_EMAIL_SMTP_HOST",
        )
        or "smtp.gmail.com"
    )

    resolved_port = smtp_port
    if resolved_port is None:
        port_str = _getenv_email("SCITEX_NOTIFICATION_EMAIL_SMTP_PORT")
        resolved_port = int(port_str) if port_str else 587

    msg = _build_message(
        to,
        subject,
        body,
        resolved_from,
        message_id,
        from_name,
        html_body,
        attachments,
        in_reply_to=in_reply_to,
        references=references,
        header_from=header_from,
    )
    _deliver(
        msg,
        to,
        resolved_from,
        resolved_password,
        resolved_host,
        resolved_port,
        ssl_context,
    )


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


def _deliver(msg, to, from_addr, password, host, port, context=None) -> None:
    """Verified STARTTLS submission; login and envelope sender are the bare address.

    The certificate is always verified (a default context when none is given):
    an unverified STARTTLS would hand the SMTP password to any interceptor.
    """
    with smtplib.SMTP(host, port) as server:
        server.starttls(context=context or ssl.create_default_context())
        if password:
            server.login(from_addr, password)
        server.send_message(msg, from_addr=from_addr, to_addrs=_envelope_recipients(to))


def send_email(
    to: str,
    subject: str,
    body: str,
    *,
    from_addr: Optional[str] = None,
    password: Optional[str] = None,
    smtp_host: Optional[str] = None,
    smtp_port: Optional[int] = None,
    message_id: Optional[str] = None,
    from_name: Optional[str] = None,
    ssl_context: Optional[ssl.SSLContext] = None,
    html_body: Optional[str] = None,
    attachments: Optional[Sequence] = None,
    in_reply_to: Optional[str] = None,
    references: Optional[Union[str, Sequence[str]]] = None,
    header_from: Optional[str] = None,
) -> None:
    """Send a plain-text email synchronously with explicit credentials.

    Public, side-channel-free wrapper over :func:`_send_email`. Unlike the
    env-driven :class:`EmailBackend` (which resolves ``from``/``password``
    from *independent* fallback chains and so can pair a sender from one
    identity with a password from another), every field here is passed in
    by the caller — the caller owns the coherent identity. Each argument
    left ``None`` still falls back to the ``SCITEX_NOTIFICATION_EMAIL_*``
    env chain documented on :func:`_send_email`.

    Pass ``message_id`` (``<local@domain>``) to fix the ``Message-ID``
    header, so replies can later be matched via ``In-Reply-To``.
    Pass ``in_reply_to`` (the parent Message-ID) and optionally
    ``references`` (the parent's chain) to send a reply that mail clients
    keep in the same conversation; use :func:`reply_subject` for the subject.
    Pass ``from_name`` to show a display name (``"Name" <from_addr>``) in the
    ``From`` header; the SMTP login and envelope sender stay ``from_addr``.
    Pass ``header_from`` (a ``+tag`` variant of ``from_addr``, for example
    ``agent+worker-1@example.org``) to show that address in ``From``. Mail apps
    that replace the display name with their address-book name, such as
    Thunderbird, then still tell several senders of one mailbox apart. Login and
    envelope sender stay ``from_addr``, and ``Reply-To`` brings replies there.
    STARTTLS verifies the server certificate (``ssl.create_default_context()``
    unless ``ssl_context`` is given). Pass ``html_body`` to add an HTML
    alternative of the same content (``multipart/alternative``, plain first);
    for a template, :func:`~scitex_notification.render_message_html` builds it.
    Pass ``attachments`` (paths or :class:`~scitex_notification.Attachment`)
    to embed images inline in the HTML part and attach PDFs; they are checked
    before connecting (see :func:`~scitex_notification.check_attachments`).

    Raises any ``smtplib`` error on failure (fail-loud — no silent ``False``).
    """
    _send_email(
        to=to,
        subject=subject,
        body=body,
        from_addr=from_addr,
        password=password,
        smtp_host=smtp_host,
        smtp_port=smtp_port,
        message_id=message_id,
        from_name=from_name,
        ssl_context=ssl_context,
        html_body=html_body,
        attachments=attachments,
        in_reply_to=in_reply_to,
        references=references,
        header_from=header_from,
    )


class EmailBackend(BaseNotifyBackend):
    """Email notification via SMTP (stdlib smtplib)."""

    name = "email"

    def __init__(
        self,
        recipient: Optional[str] = None,
        sender: Optional[str] = None,
    ):
        self.recipient = recipient or _getenv_email(
            "SCITEX_NOTIFICATION_EMAIL_TO",
        )
        self.sender = sender or _getenv_email(
            "SCITEX_NOTIFICATION_EMAIL_FROM",
            "SCITEX_SCHOLAR_EMAIL_NOREPLY",
            "SCITEX_SCHOLAR_FROM_EMAIL_ADDRESS",
            "SCITEX_EMAIL_NOREPLY",
            "SCITEX_EMAIL_AGENT",
        )

    def is_available(self) -> bool:
        has_from = bool(
            _getenv_email(
                "SCITEX_NOTIFICATION_EMAIL_FROM",
                "SCITEX_SCHOLAR_EMAIL_NOREPLY",
                "SCITEX_SCHOLAR_FROM_EMAIL_ADDRESS",
                "SCITEX_EMAIL_NOREPLY",
                "SCITEX_EMAIL_AGENT",
            )
        )
        has_password = bool(
            _getenv_email(
                "SCITEX_NOTIFICATION_EMAIL_PASSWORD",
                "SCITEX_SCHOLAR_EMAIL_PASSWORD",
                "SCITEX_SCHOLAR_FROM_EMAIL_PASSWORD",
                "SCITEX_EMAIL_PASSWORD",
            )
        )
        return has_from and has_password

    async def send(
        self,
        message: str,
        title: Optional[str] = None,
        level: NotifyLevel = NotifyLevel.INFO,
        **kwargs,
    ) -> NotifyResult:
        try:
            recipient = kwargs.get("recipient", self.recipient)
            if not recipient:
                raise ValueError(
                    "No recipient configured. Set SCITEX_NOTIFICATION_EMAIL_TO "
                    "or pass recipient= to EmailBackend()."
                )

            subject = title or f"[SciTeX] {level.value.upper()}"

            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None,
                lambda: _send_email(
                    to=recipient,
                    subject=subject,
                    body=message,
                ),
            )

            return NotifyResult(
                success=True,
                backend=self.name,
                message=message,
                timestamp=datetime.now().isoformat(),
            )
        except Exception as e:
            return NotifyResult(
                success=False,
                backend=self.name,
                message=message,
                timestamp=datetime.now().isoformat(),
                error=str(e),
            )


# EOF
