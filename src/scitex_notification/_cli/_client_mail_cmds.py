#!/usr/bin/env python3
"""CLI: read the mails of one client about one case; nothing else, nothing changed.

A caller names an agent, a case and a mail's number. Everything else comes from
the environment, which a launcher pins, and from the setting file:

  SCITEX_NOTIFICATION_CLIENT_MAIL_CONFIG     the setting file (absolute path)
  SCITEX_NOTIFICATION_CLIENT_MAIL_USER       mailbox; must be the one of the case
  SCITEX_NOTIFICATION_CLIENT_MAIL_PASSWORD   read once, then removed from the environment
  SCITEX_NOTIFICATION_CLIENT_MAIL_IMAP_HOST  IMAP server (implicit TLS, verified)
  SCITEX_NOTIFICATION_CLIENT_MAIL_IMAP_PORT  default 993
  SCITEX_NOTIFICATION_CLIENT_MAIL_AUTHSERV   name the server writes in Authentication-Results
  SCITEX_NOTIFICATION_CLIENT_MAIL_RESULT_PLACE  above or below: where it writes them,
                                             seen from its entry Received; no default
  SCITEX_NOTIFICATION_CLIENT_MAIL_LOG        log (0600); default
                                             ~/.scitex/notification/runtime/client-mail/reads.jsonl
"""

from __future__ import annotations

import contextlib
import imaplib
import json
import os
import re
import sys
from pathlib import Path

import click

ENV = "SCITEX_NOTIFICATION_CLIENT_MAIL_"


def _fail(message: str, code: int = 2) -> None:
    click.echo(f"error: {message}", err=True)
    sys.exit(code)


def _identity() -> dict:
    """The pinned values; the password leaves the environment here."""
    from .._client_mail import PLACES

    password = os.environ.pop(ENV + "PASSWORD", None)
    names = ("CONFIG", "USER", "IMAP_HOST", "AUTHSERV", "RESULT_PLACE")
    found = {name: os.environ.get(ENV + name, "").strip() for name in names}
    missing = [name for name in names if not found[name]]
    if not password:
        missing.append("PASSWORD")
    if missing:
        _fail("not configured: " + ", ".join(ENV + name for name in missing))
    port = os.environ.get(ENV + "IMAP_PORT", "993")
    if not re.fullmatch(r"\d{1,5}", port):
        _fail(ENV + "IMAP_PORT must be a number")
    if found["RESULT_PLACE"] not in PLACES:
        _fail(ENV + "RESULT_PLACE must be " + " or ".join(PLACES))
    return {**found, "password": password, "port": int(port)}


def _log_path() -> Path:
    default = Path.home() / ".scitex/notification/runtime/client-mail/reads.jsonl"
    return Path(os.environ.get(ENV + "LOG") or default)


@contextlib.contextmanager
def _session(agent: str, case_name: str):
    """(client, case, authserv) after every check that needs no server."""
    from .._client_mail import MailServer, ReadRefused, SettingsRefused, load_case
    from .._imap_archiver import ArchiveRefused
    from .._imap_drafts import connect_drafts_imap

    ident, client = _identity(), None
    try:
        case = load_case(ident["CONFIG"], agent, case_name)
        if ident["USER"].lower() != case.mailbox:
            raise SettingsRefused("the case belongs to another mailbox")
        client = connect_drafts_imap(
            ident["IMAP_HOST"], ident["port"], ident["USER"], ident.pop("password")
        )
        yield client, case, MailServer(ident["AUTHSERV"], ident["RESULT_PLACE"])
    except (SettingsRefused, ReadRefused, ArchiveRefused, PermissionError) as exc:
        _fail(str(exc))
    except (imaplib.IMAP4.error, OSError) as exc:
        # The kind only: a server's answer may quote what it was sent.
        _fail(f"mailbox or disk error: {type(exc).__name__}", code=1)
    except RecursionError:
        _fail("the parts of the mail are nested too deeply")
    finally:
        if client is not None:
            with contextlib.suppress(imaplib.IMAP4.error, OSError):
                client.logout()


def _echo(lines: list[str]) -> None:
    click.echo("\n".join(lines))


_agent = click.option(
    "--agent",
    required=True,
    help="Name of the calling agent, as in the setting file (a statement, not a proof).",
)
_case = click.argument("case_name", metavar="CASE")
_number = click.argument("number", metavar="NUMBER")


@click.group("client-mail")
def client_mail_group():
    """Read scoped client mail and check local drafts."""


@client_mail_group.command("check-length")
@click.argument("draft", type=click.File("r", encoding="utf-8"))
@click.option("--max-characters", type=click.IntRange(min=1), required=True)
@click.option("--max-ascii-characters", type=click.IntRange(min=1))
@click.option("--max-lines", type=click.IntRange(min=1))
def check_length_cmd(draft, max_characters, max_ascii_characters, max_lines):
    """Check a UTF-8 draft file (use '-' for stdin) without opening a mailbox.

    \b
    Example:
      $ scitex-notification client-mail check-length draft.txt --max-characters 300
    """
    from .._client_mail._draft_length import counted, draft_length_problem

    try:
        text = draft.read()
    except (OSError, UnicodeError):
        click.echo("下書きをUTF-8のテキストとして読み込めません。", err=True)
        raise click.exceptions.Exit(2) from None
    problem = draft_length_problem(
        text,
        max_characters=max_characters,
        max_ascii_characters=max_ascii_characters,
        max_lines=max_lines,
    )
    if problem:
        click.echo(problem)
        raise click.exceptions.Exit(1)
    characters, count = counted(text)
    click.echo(f"OK（本文{characters}字、{count}行）")


@client_mail_group.command("list")
@_case
@_agent
@click.option("--json", "as_json", is_flag=True, help="Output as JSON.")
def list_cmd(case_name, agent, as_json):
    """List the mails of CASE from every folder, with their numbers.

    \b
    Example:
      scitex-notification client-mail list case-1 --agent agent-1
    """
    from .._client_mail import list_data, list_lines, log_list, scan_case

    with _session(agent, case_name) as (client, case, authserv):
        scan = scan_case(client, case, authserv)
        log_list(_log_path(), case, scan)
        if as_json:
            _echo([json.dumps(list_data(scan, case), ensure_ascii=False, indent=2)])
        else:
            _echo(list_lines(scan, case))


def _fetch(client, case, authserv, number: str, action: str):
    """(mail, message or None): the message only when its text may be shown."""
    from .._client_mail import fetch_message, log_read, parse_message, pick, scan_case

    mail = pick(scan_case(client, case, authserv), number)
    if not (mail.auth.verified or case.show_unverified_body):
        log_read(_log_path(), case, mail, action, "refused")
        return mail, None
    log_read(_log_path(), case, mail, action, "started")
    return mail, parse_message(fetch_message(client, mail))


@client_mail_group.command("read")
@_case
@_number
@_agent
def read_cmd(case_name, number, agent):
    """Show mail NUMBER of CASE: text, and names and sizes of its attachments.

    \b
    Example:
      scitex-notification client-mail read case-1 01234567 --agent agent-1
    """
    from .._client_mail import body_text, log_read, read_lines, received_files

    with _session(agent, case_name) as (client, case, authserv):
        mail, message = _fetch(client, case, authserv, number, "read")
        if message is None:
            _echo(read_lines(mail, case, None, []))
            _fail("the text of a mail that is not confirmed is not shown", code=3)
        _echo(read_lines(mail, case, body_text(message), received_files(message)))
        log_read(_log_path(), case, mail, "read", "done")


@client_mail_group.command("save-attachments")
@_case
@_number
@_agent
@click.option("--dry-run", is_flag=True, help="Name the files, save nothing.")
@click.option("-y", "--yes", is_flag=True, help="Accepted; no question is asked.")
def save_attachments_cmd(case_name, number, agent, dry_run, yes):
    """Save the attachments of mail NUMBER of CASE; none is opened.

    They go into a new private folder below the case's `save_to` of the
    setting file.

    \b
    Example:
      scitex-notification client-mail save-attachments case-1 01234567 --agent agent-1
    """
    from .._client_mail import (
        ReadRefused,
        file_line,
        frame,
        log_read,
        received_files,
        save_files,
    )

    with _session(agent, case_name) as (client, case, authserv):
        if case.save_to is None:
            raise ReadRefused("the setting file names no save_to folder for this case")
        mail, message = _fetch(client, case, authserv, number, "save-attachments")
        if message is None:
            _fail("attachments of a mail that is not confirmed are not saved", code=3)
        files = received_files(message)
        if dry_run:
            _echo(["would save:", *frame([f"  {file_line(item)}" for item in files])])
            log_read(_log_path(), case, mail, "save-attachments", "dry-run")
            return
        folder, saved, left = save_files(
            files, case.save_to, f"{case.case}-{mail.number}"
        )
        log_read(_log_path(), case, mail, "save-attachments", "done")
        rows = [f"  {file_line(item)}" for item in saved]
        rows += [f"  NOT saved (size or count limit): {file_line(i)}" for i in left]
        _echo([f"saved, not opened, below: {folder}", *frame(rows)])
        if left:
            _fail(f"{len(left)} file(s) over the size or count limit", code=1)


COMMANDS = [client_mail_group]

# EOF
