#!/usr/bin/env python3
"""Which mailbox to read and how to obtain its password, without ever printing it.

Resolution (later wins):

1. ``notification.mail_reader`` in the SciTeX local config files
   (``~/.scitex/notification/config.yaml``, then the project's)::

       notification:
         mail_reader:
           default_account: operator
           accounts:
             operator:
               user: someone@example.org
               imap_host: imap.example.org
               imap_port: 993
               # argv whose stdout is the password (no shell; no secret here)
               password_command: [/usr/bin/python3, -I, /opt/verifier.py, name.gpg, /path/name.gpg]

2. Environment: ``SCITEX_NOTIFICATION_MAIL_USER``, ``..._IMAP_HOST``,
   ``..._IMAP_PORT``, ``..._IMAP_TLS`` ("0" only for loopback),
   ``..._PASSWORD`` (read once, then removed from the environment) and
   ``..._PASSWORD_COMMAND`` (a JSON array argv).

The password command runs without a shell, with a minimal environment and
a timeout; its output is never echoed, and a failure is reported without it.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .._local_config import read_config_section
from ._client import MailReadRefused

SECTION = "mail_reader"
ENV = "SCITEX_NOTIFICATION_MAIL_"
_PASSTHROUGH_ENV = (
    "GNUPGHOME",
    "SCITEX_EMAIL_GNUPGHOME",
    "GPG_AGENT_INFO",
    "SCITEX_DIR",
)


@dataclass(frozen=True)
class MailAccount:
    """A mailbox identity. ``repr`` never shows the password."""

    name: str
    user: str
    host: str
    port: int = 993
    tls: bool = True
    password: str | None = field(default=None, repr=False)
    password_command: tuple[str, ...] = ()

    def public(self) -> dict:
        return {
            "account": self.name,
            "user": self.user,
            "host": self.host,
            "port": self.port,
        }


def _argv(value) -> tuple[str, ...]:
    if not value:
        return ()
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            raise MailReadRefused(
                ENV + "PASSWORD_COMMAND must be a JSON array of strings"
            ) from None
    if not isinstance(value, (list, tuple)) or not all(
        isinstance(v, str) for v in value
    ):
        raise MailReadRefused("password_command must be a list of strings")
    return tuple(value)


def load_mail_account(account: str | None = None, config_path=None) -> MailAccount:
    """Resolve one account from local config and environment overrides."""
    section = read_config_section(SECTION, config_path)
    accounts = section.get("accounts") or {}
    name = account or os.environ.get(ENV + "ACCOUNT") or section.get("default_account")
    entry = {}
    if name:
        entry = accounts.get(name) if isinstance(accounts, dict) else None
        if entry is None and account:
            known = sorted(accounts) if isinstance(accounts, dict) else []
            raise MailReadRefused(
                f"no mail account {account!r} in config; known: {known}"
            )
        entry = entry or {}
    user = os.environ.get(ENV + "USER") or entry.get("user") or ""
    host = os.environ.get(ENV + "IMAP_HOST") or entry.get("imap_host") or ""
    try:
        port = int(os.environ.get(ENV + "IMAP_PORT") or entry.get("imap_port") or 993)
    except ValueError:
        raise MailReadRefused(ENV + "IMAP_PORT must be a number") from None
    tls_raw = os.environ.get(ENV + "IMAP_TLS")
    tls = (
        (tls_raw.strip() != "0")
        if tls_raw is not None
        else bool(entry.get("tls", True))
    )
    password = os.environ.pop(ENV + "PASSWORD", None)
    command = _argv(
        os.environ.get(ENV + "PASSWORD_COMMAND") or entry.get("password_command")
    )
    missing = [n for n, v in (("user", user), ("imap_host", host)) if not v]
    if missing:
        raise MailReadRefused(
            "mail account not configured (missing "
            + ", ".join(missing)
            + f"); set notification.{SECTION} in config.yaml or {ENV}* variables"
        )
    return MailAccount(
        name=str(name or user),
        user=str(user),
        host=str(host),
        port=port,
        tls=tls,
        password=password,
        password_command=command,
    )


def resolve_password(account: MailAccount, timeout: float = 40) -> str:
    """The password from the account, else from its password command."""
    if account.password:
        return account.password
    if not account.password_command:
        raise MailReadRefused(
            f"no password for {account.user}: set password_command or {ENV}PASSWORD"
        )
    home = Path.home()
    env = {
        "HOME": str(home),
        "PATH": "/usr/bin:/bin:/opt/homebrew/bin",
        "LANG": "C.UTF-8",
        "USER": home.name,
    }
    for name in _PASSTHROUGH_ENV:
        if os.environ.get(name):
            env[name] = os.environ[name]
    try:
        result = subprocess.run(
            list(account.password_command),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MailReadRefused(
            f"password command failed to run ({type(exc).__name__})"
        ) from None
    if result.returncode:
        raise MailReadRefused(f"password command rejected (exit {result.returncode})")
    try:
        value = result.stdout.decode("utf-8").rstrip("\r\n")
    except UnicodeDecodeError:
        raise MailReadRefused("password command output is not UTF-8") from None
    if not value or "\0" in value or "\n" in value:
        raise MailReadRefused("password command output has an invalid format")
    return value


def open_mail_account(account: MailAccount, timeout=30, write: bool = False):
    """Connect and log in to ``account`` (read-only, or write-guarded with ``write``)."""
    from ._client import connect_mail_reader

    password = resolve_password(account)
    try:
        return connect_mail_reader(
            account.host,
            account.port,
            account.user,
            password,
            tls=account.tls,
            timeout=timeout,
            write=write,
        )
    finally:
        password = None  # noqa: F841 - drop the reference promptly


# EOF
