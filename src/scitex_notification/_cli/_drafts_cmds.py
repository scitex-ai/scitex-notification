#!/usr/bin/env python3
"""CLI: place email drafts in a mailbox's Drafts folder (never send), list and show them.

`drafts trash` and `drafts set-cc` are in :mod:`._drafts_edit_cmds`.

The mailbox identity comes from the environment only, so a launcher can pin
it and callers can supply only the content:

  SCITEX_NOTIFICATION_DRAFTS_USER       mailbox address (also the From address)
  SCITEX_NOTIFICATION_DRAFTS_PASSWORD   read once, then removed from the environment
  SCITEX_NOTIFICATION_DRAFTS_IMAP_HOST  IMAP server (implicit TLS)
  SCITEX_NOTIFICATION_DRAFTS_IMAP_PORT  default 993
  SCITEX_NOTIFICATION_DRAFTS_IMAP_TLS   "0" allowed only for a loopback host (tests)
  SCITEX_NOTIFICATION_DRAFTS_LOG        append log (0600); default
                                        ~/.scitex/notification/runtime/drafts/drafts-log.jsonl
"""

from __future__ import annotations

import datetime as dt
import imaplib
import json
import os
import sys
import zoneinfo
from pathlib import Path

import click

ENV = "SCITEX_NOTIFICATION_DRAFTS_"
MAX_BODY_BYTES = 1024 * 1024
DISPLAY_TZ = "Asia/Tokyo"
NOT_PLACED = "(not placed by this tool)"


def _emit(payload: dict) -> None:
    click.echo(json.dumps(payload, ensure_ascii=False, indent=2))


def _fail(message: str, code: int = 2) -> None:
    _emit({"success": False, "error": message})
    sys.exit(code)


def _identity(need_password: bool) -> dict:
    password = os.environ.pop(ENV + "PASSWORD", None)
    user = os.environ.get(ENV + "USER", "").strip()
    host = os.environ.get(ENV + "IMAP_HOST", "").strip()
    missing = [n for n, v in (("USER", user), ("IMAP_HOST", host)) if not v]
    if need_password and not password:
        missing.append("PASSWORD")
    if missing:
        _fail("not configured: " + ", ".join(ENV + n for n in missing))
    try:
        port = int(os.environ.get(ENV + "IMAP_PORT", "993"))
    except ValueError:
        _fail(ENV + "IMAP_PORT must be a number")
    tls = os.environ.get(ENV + "IMAP_TLS", "1").strip() != "0"
    return {"user": user, "password": password, "host": host, "port": port, "tls": tls}


def _send_later_marker(schedule: dict | None, zone) -> str:
    """'⏰ send-later 2026-12-07 08:30 JST (recur: daily)  ', or '' when unscheduled.

    A send time that could not be parsed is shown as written, never dropped.
    """
    if schedule is None:
        return ""
    if schedule["at"] is None:
        when = f"UNPARSED {schedule['raw']!r}"
    else:
        at = dt.datetime.fromisoformat(schedule["at"]).astimezone(zone)
        when = at.strftime("%Y-%m-%d %H:%M %Z")
    recur = f" (recur: {schedule['recur']})" if schedule["recur"] else ""
    return f"⏰ send-later {when}{recur}  "


def _subfolder_note(scan: dict, folder: str) -> str:
    """One line on Send Later's subfolder: found or not, subscribed, how full."""
    mailbox = scan["send_later_mailbox"]
    elsewhere = scan["send_later_elsewhere"]
    also = (
        f"; a folder of that name elsewhere: {', '.join(elsewhere)}"
        if elsewhere
        else ""
    )
    if mailbox is None:
        return f"no {folder!r} subfolder of Drafts on the server{also}"
    subscribed = {
        True: "subscribed",
        False: "NOT subscribed (a mail client hides it)",
        None: "subscription unknown",
    }[scan["send_later_subscribed"]]
    count = scan["send_later_messages"]
    held = "message count unknown" if count is None else f"{count} message(s)"
    return f"{mailbox}: {subscribed}, {held}{also}"


def _log_path() -> Path:
    default = Path.home() / ".scitex/notification/runtime/drafts/drafts-log.jsonl"
    return Path(os.environ.get(ENV + "LOG") or default)


def _hidden_path() -> Path:
    """Domains whose mail text is never shown, one per line."""
    return Path.home() / ".scitex/notification/drafts-hidden-text.txt"


def _read_body(path: str) -> str:
    raw = Path(path).read_bytes()
    if len(raw) > MAX_BODY_BYTES:
        _fail(f"body file exceeds {MAX_BODY_BYTES} bytes")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        _fail("body file must be UTF-8")


def _connect(ident: dict):
    from .._imap_drafts import connect_drafts_imap

    return connect_drafts_imap(
        ident["host"], ident["port"], ident["user"], ident["password"], tls=ident["tls"]
    )


@click.group("drafts")
def drafts_group():
    """Place reply drafts in the mailbox's Drafts folder; nothing is ever sent."""


@drafts_group.command("put")
@click.option(
    "--to",
    "to",
    required=True,
    multiple=True,
    help="recipient: addr@host or 'Name <addr@host>'; comma separated, repeatable",
)
@click.option(
    "--cc",
    "cc",
    multiple=True,
    help="Cc recipient, written like --to; comma separated, repeatable",
)
@click.option("--subject", required=True, help="subject line")
@click.option(
    "--body-file",
    required=True,
    type=click.Path(exists=True, dir_okay=False),
    help="UTF-8 plain-text body",
)
@click.option(
    "--attach",
    multiple=True,
    type=click.Path(dir_okay=False),
    help="image or PDF to attach (repeatable)",
)
@click.option("--in-reply-to", help="parent Message-ID <local@domain> (makes a reply)")
@click.option(
    "--references", multiple=True, help="parent's References IDs (repeatable)"
)
@click.option("--draft-id", help="stable id; a draft with the same id is refused")
@click.option("--from-name", help="display name for the From header")
@click.option(
    "--why-needed",
    default="",
    metavar="SENTENCE",
    help="why this mail is still needed after the ones found; logged, with --seen",
)
@click.option(
    "--seen",
    default="",
    metavar="CODE",
    help="the code printed with the list of mails found",
)
@click.option(
    "--owner-word",
    default="",
    metavar="'uid N: ...'",
    help="only if the mailbox owner asked in mail N to place this same mail again; with --seen",
)
@click.option(
    "--dry-run", is_flag=True, help="build and check only; no IMAP connection"
)
def put_cmd(
    to,
    cc,
    subject,
    body_file,
    attach,
    in_reply_to,
    references,
    draft_id,
    from_name,
    why_needed,
    seen,
    owner_word,
    dry_run,
):
    """Build a draft and IMAP-APPEND it to the Drafts folder with \\Draft.

    \b
    Examples:
      scitex-notification drafts put --to a@example.org --subject 'Re: hello' \\
          --body-file reply.txt --in-reply-to '<id@example.org>' --dry-run
      scitex-notification drafts put --to a@example.org --subject Hi \\
          --body-file body.txt --attach quote.pdf --draft-id triage-20261203-1
      scitex-notification drafts put --to '山口 様 <a@example.org>' \\
          --cc b@example.org --cc 'Carol <c@example.org>' --subject Hi \\
          --body-file body.txt --dry-run

    A recipient without a valid address is refused (exit 2); nothing is placed.
    Sent, Trash and the drafts folders are searched for every recipient, 90
    days back. The same mail (it answers the same message, has the same
    subject outside a thread, or a text at least 70 % alike) is refused. Any
    other mail found is listed with a code: read the list, and if this mail
    is still needed, repeat with --seen CODE --why-needed SENTENCE.
    """
    from .._imap_drafts import DraftRefused, MailsFound, build_draft, put_draft

    ident = _identity(need_password=not dry_run)
    try:
        draft = build_draft(
            from_addr=ident["user"],
            to=list(to),
            cc=list(cc) or None,
            subject=subject,
            body=_read_body(body_file),
            attachments=list(attach) or None,
            in_reply_to=in_reply_to,
            references=list(references) or None,
            draft_id=draft_id,
            from_name=from_name,
        )
    except DraftRefused as exc:
        _fail(str(exc))
    summary = {
        "draft_id": draft.draft_id,
        "to": draft.to,
        "cc": draft.cc,
        "subject": draft.subject,
        "bytes": len(draft.raw),
        "attachments": len(attach),
        "reply": bool(in_reply_to),
    }
    if dry_run:
        _emit({"success": True, "dry_run": True, **summary})
        return
    client = None
    try:
        client = _connect(ident)
        placed = put_draft(
            client,
            draft,
            log_path=_log_path(),
            why_needed=why_needed,
            seen=seen,
            owner_word=owner_word,
            hidden_path=_hidden_path(),
        )
    except MailsFound as exc:
        found = [f.as_dict() for f in exc.found]
        _emit({"success": False, "error": str(exc), "seen": exc.seen, "found": found})
        sys.exit(2)
    except (DraftRefused, PermissionError) as exc:
        _fail(str(exc))
    except (imaplib.IMAP4.error, OSError) as exc:
        _fail(f"IMAP error: {type(exc).__name__}: {exc}", code=1)
    finally:
        if client is not None:
            try:
                client.logout()
            except (imaplib.IMAP4.error, OSError):
                pass
    _emit({"success": True, **summary, "placed": placed.as_dict()})


@drafts_group.command("list")
@click.option("--json", "as_json", is_flag=True, help="Output as structured JSON")
@click.option(
    "--scheduled/--unscheduled",
    "scheduled",
    default=None,
    help="only drafts scheduled with Send Later / only drafts that are not",
)
@click.option(
    "--tz", default=DISPLAY_TZ, show_default=True, help="time zone of the marker"
)
@click.option(
    "--send-later-folder",
    envvar=ENV + "SEND_LATER_FOLDER",
    default="Send Later",
    show_default=True,
    help="Send Later's subfolder of Drafts, read too; '' to skip it",
)
def list_cmd(as_json, scheduled, tz, send_later_folder):
    """List drafts placed by this tool or scheduled with Send Later; read-only.

    A draft the mailbox owner scheduled with the Thunderbird Send Later add-on
    (X-Send-Later-At) is marked "⏰ send-later <time>": it is queued to be
    sent, so leave it alone. The Drafts folder and the add-on's subfolder of
    it are read; the output names the folders examined.

    \b
    Examples:
      scitex-notification drafts list
      scitex-notification drafts list --json
      scitex-notification drafts list --scheduled
    """
    from .._imap_drafts import DraftRefused, scan_drafts

    try:
        zone = zoneinfo.ZoneInfo(tz)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        _fail(f"unknown time zone: {tz!r}")
    ident = _identity(need_password=True)
    client = None
    try:
        client = _connect(ident)
        scan = scan_drafts(client, send_later_folder)
        drafts = scan["drafts"]
    except (DraftRefused, PermissionError) as exc:
        _fail(str(exc))
    except (imaplib.IMAP4.error, OSError) as exc:
        _fail(f"IMAP error: {type(exc).__name__}: {exc}", code=1)
    finally:
        if client is not None:
            try:
                client.logout()
            except (imaplib.IMAP4.error, OSError):
                pass
    if scheduled is not None:
        drafts = [d for d in drafts if (d["send_later"] is not None) == scheduled]
    queued = sum(d["send_later"] is not None for d in drafts)
    if as_json:
        _emit(
            {
                "success": True,
                "count": len(drafts),
                "scheduled": queued,
                "mailboxes": scan["mailboxes"],
                "send_later_mailbox": scan["send_later_mailbox"],
                "send_later_messages": scan["send_later_messages"],
                "send_later_subscribed": scan["send_later_subscribed"],
                "send_later_elsewhere": scan["send_later_elsewhere"],
                "drafts": drafts,
            }
        )
        return
    click.echo(
        f"{len(drafts)} draft(s) placed by this tool or scheduled with Send Later"
        f" ({queued} scheduled)"
    )
    click.echo("  examined: " + ", ".join(scan["mailboxes"]))
    if send_later_folder:
        click.echo("  " + _subfolder_note(scan, send_later_folder))
    for d in drafts:
        marker = _send_later_marker(d["send_later"], zone)
        click.echo(
            f"  [{d['mailbox']}] uid {d['uid']}  {marker}"
            f"{d['draft_id'] or NOT_PLACED}  to {d['to']}  | {d['subject']}"
        )


@drafts_group.command("show")
@click.option("--mailbox", required=True, help="folder as `drafts list` names it")
@click.option("--uid", required=True, type=int, help="UID as `drafts list` shows it")
@click.option("--json", "as_json", is_flag=True, help="Output as structured JSON")
@click.option(
    "--send-later-folder",
    envvar=ENV + "SEND_LATER_FOLDER",
    default="Send Later",
    show_default=True,
    help="Send Later's subfolder of Drafts, readable too; '' to exclude it",
)
def show_cmd(mailbox, uid, as_json, send_later_folder):
    """Print one draft's headers and text body; read-only.

    Only the Drafts folder and its Send Later subfolder can be read. The
    message is fetched with BODY.PEEK, so no flag changes. Attachments are
    named, never decoded.

    \b
    Examples:
      scitex-notification drafts show --mailbox Drafts --uid 816
      scitex-notification drafts show --mailbox 'Drafts/Send Later' --uid 2 --json
    """
    from .._imap_drafts import DraftRefused, show_draft

    ident = _identity(need_password=True)
    client = None
    try:
        client = _connect(ident)
        shown = show_draft(client, mailbox, uid, send_later_folder)
    except (DraftRefused, PermissionError) as exc:
        _fail(str(exc))
    except (imaplib.IMAP4.error, OSError) as exc:
        _fail(f"IMAP error: {type(exc).__name__}: {exc}", code=1)
    finally:
        if client is not None:
            try:
                client.logout()
            except (imaplib.IMAP4.error, OSError):
                pass
    if as_json:
        _emit({"success": True, **shown})
        return
    for field in ("from", "to", "cc", "subject", "date"):
        if shown[field]:
            click.echo(f"{field.capitalize()}: {shown[field]}")
    click.echo(
        f"Mailbox: {shown['mailbox']}  UID: {shown['uid']}  Size: {shown['size']}"
    )
    if shown["send_later"] is not None:
        zone = zoneinfo.ZoneInfo(DISPLAY_TZ)
        click.echo(_send_later_marker(shown["send_later"], zone).rstrip())
    for part in shown["attachments"]:
        click.echo(f"Attachment: {part['filename']} ({part['type']})")
    if shown["truncated"]:
        click.echo("TRUNCATED: the message is longer than what was read")
    click.echo("")
    click.echo(shown["text"])


COMMANDS = [drafts_group]

# EOF
