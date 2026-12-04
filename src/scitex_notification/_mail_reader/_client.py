#!/usr/bin/env python3
"""A strictly read-only IMAP client: the archive/draft allowances cannot be opened."""

from __future__ import annotations

import imaplib
import ipaddress
import ssl

from .._imap_archiver._guard import _GuardMixin


class MailReadRefused(Exception):
    """The read cannot proceed safely; nothing more is sent."""


class _ReadOnlyMixin(_GuardMixin):
    """The package guard with every write allowance sealed shut.

    The guard already refuses STORE, COPY, MOVE, EXPUNGE, APPEND, SELECT,
    CLOSE, DELETE, CREATE, RENAME and any fetch that would set ``\\Seen``
    (only ``BODY.PEEK[...]``, ``RFC822.SIZE``, ``FLAGS``, ``BODYSTRUCTURE``
    and ``INTERNALDATE`` pass). Here the two allowances that could widen it
    (archive into Trash, one APPEND into Drafts) raise instead, so this
    client can only LIST, STATUS, EXAMINE, SEARCH and peek.
    """

    def approve_archive(self, uids, destination):  # noqa: D401
        raise PermissionError("the mail reader is read-only: no archive allowance")

    def approve_draft_append(self, drafts_mailbox):
        raise PermissionError("the mail reader is read-only: no APPEND allowance")


class ReadOnlyIMAP4_SSL(_ReadOnlyMixin, imaplib.IMAP4_SSL):
    """Implicit-TLS IMAP that can only read (EXAMINE / LIST / STATUS / SEARCH / PEEK)."""


class ReadOnlyIMAP4(_ReadOnlyMixin, imaplib.IMAP4):
    """Plain-socket variant, for loopback test servers only."""


def is_read_only(client) -> bool:
    return isinstance(client, _ReadOnlyMixin)


def require_read_only(client) -> None:
    if not is_read_only(client):
        raise MailReadRefused("the mail reader needs its read-only IMAP client")


def _is_loopback(host: str) -> bool:
    if str(host).lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def connect_mail_reader(
    host: str, port: int, user: str, password: str, tls: bool = True, timeout=30
):
    """Log in with the read-only client (implicit TLS, certificate verified).

    ``tls=False`` is allowed only for a loopback host (local test servers).
    The password is used for LOGIN only; it is never logged or returned, and
    a login error is reported without the server's text.
    """
    if not tls and not _is_loopback(host):
        raise MailReadRefused("plain IMAP is allowed only to a loopback address")
    if tls:
        client = ReadOnlyIMAP4_SSL(
            host, int(port), ssl_context=ssl.create_default_context(), timeout=timeout
        )
    else:
        client = ReadOnlyIMAP4(host, int(port), timeout=timeout)
    try:
        client.login(user, password)
    except imaplib.IMAP4.error:
        try:
            client.shutdown()
        except OSError:
            pass
        raise MailReadRefused(f"IMAP login rejected for {user}") from None
    return client


# EOF
