#!/usr/bin/env python3
"""CLI: file delivered agent notices into subfolders of one parent folder.

The mailbox identity and the bounds come from the environment only, so a
launcher can pin them and callers can supply nothing but the run mode:

  SCITEX_NOTIFICATION_FILING_USER       mailbox address (the notices' recipient)
  SCITEX_NOTIFICATION_FILING_PASSWORD   read once, then removed from the environment
  SCITEX_NOTIFICATION_FILING_IMAP_HOST  IMAP server (implicit TLS)
  SCITEX_NOTIFICATION_FILING_IMAP_PORT  default 993
  SCITEX_NOTIFICATION_FILING_IMAP_TLS   "0" allowed only for a loopback host (tests)
  SCITEX_NOTIFICATION_FILING_PARENT     the one folder notices are filed under
  SCITEX_NOTIFICATION_FILING_SENDER     the notice sender's address
  SCITEX_NOTIFICATION_FILING_JUNK       the junk folder(s) `rescue` reads, one exact
                                        name per line (required by it)
  SCITEX_NOTIFICATION_FILING_AUTHSERV    trusted Authentication-Results server (required by rescue)
  SCITEX_NOTIFICATION_FILING_LOG        move log (0600); default
                                        ~/.scitex/notification/runtime/notice-filing/filing-log.jsonl

Which notice goes to which subfolder is the knob
``notification.notice_filing`` in ``~/.scitex/notification/notice-filing.yaml``
(host-private overrides: ``config.yaml`` next to it).
"""

from __future__ import annotations

import imaplib
import json
import os
import re
import sys
import time
from pathlib import Path

import click

ENV = "SCITEX_NOTIFICATION_FILING_"
MAX_WAIT_SECONDS = 120
POLL_SECONDS = 4


def _emit(payload: dict) -> None:
    click.echo(json.dumps(payload, ensure_ascii=False, indent=2))


def _fail(message: str, code: int = 2) -> None:
    _emit({"success": False, "error": message})
    sys.exit(code)


def _identity() -> dict:
    password = os.environ.pop(ENV + "PASSWORD", None)
    names = ("USER", "IMAP_HOST", "PARENT", "SENDER")
    values = {name: os.environ.get(ENV + name, "").strip() for name in names}
    missing = [name for name in names if not values[name]]
    if not password:
        missing.append("PASSWORD")
    if missing:
        _fail("not configured: " + ", ".join(ENV + name for name in missing))
    try:
        port = int(os.environ.get(ENV + "IMAP_PORT", "993"))
    except ValueError:
        _fail(ENV + "IMAP_PORT must be a number")
    tls = os.environ.get(ENV + "IMAP_TLS", "1").strip() != "0"
    return {**values, "password": password, "port": port, "tls": tls}


def _log_path() -> Path:
    default = Path.home() / ".scitex/notification/runtime/notice-filing"
    return Path(os.environ.get(ENV + "LOG") or default / "filing-log.jsonl")


def _connect(ident: dict):
    from .._imap_drafts import connect_drafts_imap

    return connect_drafts_imap(
        ident["IMAP_HOST"],
        ident["port"],
        ident["USER"],
        ident["password"],
        tls=ident["tls"],
    )


def _logout(client) -> None:
    if client is None:
        return
    try:
        client.logout()
    except (imaplib.IMAP4.error, OSError):
        pass


def _load_config():
    from .._notice_filing import FilingConfigError, load_filing_config

    try:
        return load_filing_config()
    except FilingConfigError as exc:
        _fail(f"notice_filing config: {exc}")


@click.group("notices")
def notices_group():
    """File delivered agent notices into the operator's subfolders (move only)."""


@notices_group.command("show-config")
@click.option("--agent", default=None, help="show the folder for this agent's notice")
@click.option("--subject", default="", help="subject of that notice (for rules)")
@click.option("--json", "as_json", is_flag=True, help="Output as structured JSON")
def show_config_cmd(agent, subject, as_json):
    """Print the resolved filing knob; no mailbox is contacted.

    \b
    Examples:
      scitex-notification notices show-config --json
      scitex-notification notices show-config --agent office --subject '[SciTeX-office] DONE: x'
    """
    from .._notice_filing import resolve_folder

    config = _load_config()
    payload = {"success": True, **config.as_dict()}
    if agent is not None:
        payload["folder"] = resolve_folder(config, agent, subject)
    if as_json:
        _emit(payload)
        return
    for key, value in payload.items():
        if key != "success":
            click.echo(f"{key}: {json.dumps(value, ensure_ascii=False)}")


@notices_group.command("list-folders")
@click.option("--json", "as_json", is_flag=True, help="Output as structured JSON")
@click.option(
    "--all-names",
    is_flag=True,
    help="Print every folder name of the mailbox instead (one LIST, names only)",
)
def list_folders_cmd(as_json, all_names):
    """List the filing parent folder and its subfolders; read-only (LIST).

    No other folder of the mailbox is named and no folder is opened. With
    --all-names every folder name the server lists is printed instead, as the
    server spells it and decoded, so the parent can be pinned by its real
    name: one LIST, no folder opened, no counts.

    \b
    Examples:
      scitex-notification notices list-folders
      scitex-notification notices list-folders --json
      scitex-notification notices list-folders --all-names --json
    """
    from .._notice_filing import (
        FilingRefused,
        list_all_folder_names,
        list_filing_folders,
    )

    ident = _identity()
    client = None
    try:
        client = _connect(ident)
        if all_names:
            entries = list_all_folder_names(client)
        else:
            folders = list_filing_folders(client, ident["PARENT"])
    except (FilingRefused, PermissionError) as exc:
        _fail(str(exc))
    except (imaplib.IMAP4.error, OSError) as exc:
        _fail(f"IMAP error: {type(exc).__name__}: {exc}", code=1)
    finally:
        _logout(client)
    if all_names:
        if as_json:
            _emit({"success": True, "names": entries})
            return
        for entry in entries:
            click.echo(json.dumps(entry, ensure_ascii=False))
        return
    names = sorted(folders.children)
    if as_json:
        _emit(
            {
                "success": True,
                "parent": folders.parent_display,
                "delimiter": folders.delimiter,
                "folders": names,
            }
        )
        return
    click.echo(f"parent: {folders.parent_display} (delimiter {folders.delimiter!r})")
    for name in names:
        click.echo(f"  {name}")


def _run_until_seen(client, ident, config, apply, wanted, wait):
    """Run filing; with ``wanted`` repeat until that notice was examined."""
    from .._notice_filing import file_notices

    deadline = time.monotonic() + wait
    moved, plan = [], None
    while True:
        plan = file_notices(
            client,
            config,
            parent=ident["PARENT"],
            sender=ident["SENDER"],
            owner=ident["USER"],
            apply=apply,
            log_path=_log_path(),
        )
        moved += plan.moved
        arrived = wanted is None or wanted in plan.seen
        if arrived or plan.error or not plan.enabled:
            break
        if time.monotonic() + POLL_SECONDS > deadline:
            break
        time.sleep(POLL_SECONDS)
    plan.moved = moved
    return plan, wanted is None or wanted in plan.seen


@notices_group.command("move")
@click.option("--dry-run", is_flag=True, help="plan only; nothing moves (the default)")
@click.option("--yes", "-y", "yes", is_flag=True, help="move; without it, a dry run")
@click.option(
    "--message-id",
    default=None,
    help="Message-ID of a notice just sent; with --wait, poll until it arrives",
)
@click.option(
    "--wait",
    type=click.IntRange(0, MAX_WAIT_SECONDS),
    default=0,
    show_default=True,
    help="seconds to keep polling for --message-id",
)
@click.option("--json", "as_json", is_flag=True, help="Output as structured JSON")
def move_cmd(dry_run, yes, message_id, wait, as_json):
    """Move agent notices from INBOX into their subfolder of the parent folder.

    A dry run unless --yes (and --dry-run wins over it). Only notices from the pinned sender to the
    mailbox owner are considered; the only write is UID MOVE into an
    existing subfolder of the pinned parent. A notice that cannot be filed
    stays in INBOX. Exit 0 also when nothing moved; 1 when a move failed.

    \b
    Examples:
      scitex-notification notices move
      scitex-notification notices move --yes --message-id '<id@host>' --wait 30
    """
    from .._imap_drafts._place import message_id_hash
    from .._notice_filing import FilingRefused, describe_filing

    apply = yes and not dry_run
    config = _load_config()
    if not config.enabled:
        _emit({"success": True, "enabled": False, "moved": []})
        return
    ident = _identity()
    wanted = message_id_hash(message_id) if message_id else None
    client = None
    try:
        client = _connect(ident)
        plan, arrived = _run_until_seen(client, ident, config, apply, wanted, wait)
    except (FilingRefused, PermissionError) as exc:
        _fail(str(exc))
    except (imaplib.IMAP4.error, OSError) as exc:
        _fail(f"IMAP error: {type(exc).__name__}: {exc}", code=1)
    finally:
        _logout(client)
    if as_json:
        _emit({"success": plan.error is None, **plan.as_dict(), "arrived": arrived})
    else:
        for line in describe_filing(plan):
            click.echo(line)
        if wanted is not None and not arrived:
            click.echo("the awaited notice was not in INBOX yet; it stays there")
    if plan.error is not None:
        sys.exit(1)


@notices_group.command("restore")
@click.option("--dry-run", is_flag=True, help="plan only; nothing moves (the default)")
@click.option("--yes", "-y", "yes", is_flag=True, help="move; without it, a dry run")
@click.option("--json", "as_json", is_flag=True, help="Output as structured JSON")
def restore_cmd(dry_run, yes, as_json):
    """Move filed mail back from the parent's subfolders into INBOX.

    The way back when filing is switched off. A dry run unless --yes (and
    --dry-run wins over it); the dry run prints how many messages each
    subfolder holds. The only write is UID MOVE from an existing subfolder
    of the pinned parent into INBOX, which keeps read/unread state. Mail
    naming a protected address stays where it is. No folder is removed.
    Exit 0 also when nothing moved; 1 when a move failed.

    \b
    Examples:
      scitex-notification notices restore
      scitex-notification notices restore --yes --json
    """
    from .._notice_filing import FilingRefused, describe_restore, restore_notices

    ident = _identity()
    client = None
    try:
        client = _connect(ident)
        plan = restore_notices(
            client,
            parent=ident["PARENT"],
            apply=yes and not dry_run,
            log_path=_log_path(),
        )
    except (FilingRefused, PermissionError) as exc:
        _fail(str(exc))
    except (imaplib.IMAP4.error, OSError) as exc:
        _fail(f"IMAP error: {type(exc).__name__}: {exc}", code=1)
    finally:
        _logout(client)
    if as_json:
        _emit({"success": plan.error is None, **plan.as_dict()})
    else:
        for line in describe_restore(plan):
            click.echo(line)
    if plan.error is not None:
        sys.exit(1)


def _rescue_until_seen(client, ident, junk_names, options, wanted, wait):
    """Rescue from each junk folder; with ``wanted`` repeat until it was seen."""
    from .._notice_filing import rescue_notices, rescue_wanted

    deadline = time.monotonic() + wait
    moved = {name: [] for name in junk_names}
    while True:
        plans = [
            rescue_notices(
                client,
                junk=name,
                sender=ident["SENDER"],
                owner=ident["USER"],
                log_path=_log_path(),
                reserved=(ident["PARENT"],),
                **options,
            )
            for name in junk_names
        ]
        for name, plan in zip(junk_names, plans):
            moved[name] += plan.moved
        seen = any(rescue_wanted(plan, wanted) for plan in plans)
        if seen or any(plan.error for plan in plans):
            break
        if time.monotonic() + POLL_SECONDS > deadline:
            break
        time.sleep(POLL_SECONDS)
    for name, plan in zip(junk_names, plans):
        plan.moved = moved[name]
    return plans


@notices_group.command("rescue")
@click.option("--dry-run", is_flag=True, help="plan only; nothing moves (the default)")
@click.option("--yes", "-y", "yes", is_flag=True, help="move; without it, a dry run")
@click.option(
    "--all",
    "list_all",
    is_flag=True,
    help="also list date, From and Subject of the other mail in junk (never moved)",
)
@click.option(
    "--why",
    is_flag=True,
    help="show the filter-added header lines of up to 3 of our notices in junk",
)
@click.option(
    "--auto",
    is_flag=True,
    help="do nothing unless notification.junk_rescue.enabled is true (the send hook)",
)
@click.option(
    "--message-id",
    default=None,
    help="Message-ID of a notice just sent; with --wait, poll until it is in junk",
)
@click.option(
    "--wait",
    type=click.IntRange(0, MAX_WAIT_SECONDS),
    default=0,
    show_default=True,
    help="seconds to keep polling for --message-id",
)
@click.option("--json", "as_json", is_flag=True, help="Output as structured JSON")
def rescue_cmd(dry_run, yes, list_all, why, auto, message_id, wait, as_json):
    """Move our own notices out of the junk folder into INBOX.

    The mail server files some agent notices as spam. A dry run unless
    --yes (and --dry-run wins over it). Only notices from the pinned sender
    to the mailbox owner move, with UID MOVE, which keeps read/unread
    state; everything else stays in junk. Listed per message: date, From
    and Subject; no body is read. Mail naming a protected address is
    counted only. Exit 0 also when nothing moved; 1 when a move failed.

    \b
    Examples:
      scitex-notification notices rescue
      scitex-notification notices rescue --all --json
      scitex-notification notices rescue --yes --message-id '<id@host>' --wait 60
    """
    from .._notice_filing import (
        FilingRefused,
        describe_rescue,
        is_reserved_folder,
    )
    from .._notice_filing._config import load_junk_rescue_enabled

    if auto and not load_junk_rescue_enabled():
        _emit({"success": True, "enabled": False, "moved": 0})
        return
    ident = _identity()
    junk = [
        name.strip()
        for name in os.environ.get(ENV + "JUNK", "").splitlines()
        if name.strip()
    ]
    if not junk:
        _fail("not configured: " + ENV + "JUNK")
    # Every pinned name is judged before anything is contacted: one reserved
    # name refuses the whole run, also for the folders named before it.
    if any(is_reserved_folder(name, (ident["PARENT"],)) for name in junk):
        _fail("a pinned junk folder name is reserved; nothing was contacted")
    authserv = os.environ.get(ENV + "AUTHSERV", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9.-]{1,255}", authserv):
        _fail("invalid or missing " + ENV + "AUTHSERV")
    options = {
        "authserv": authserv,
        "apply": yes and not dry_run,
        "list_all": list_all,
        "why": why,
    }
    client = None
    try:
        client = _connect(ident)
        plans = _rescue_until_seen(client, ident, junk, options, message_id, wait)
    except (FilingRefused, PermissionError) as exc:
        _fail(str(exc))
    except (imaplib.IMAP4.error, OSError) as exc:
        _fail(f"IMAP error: {type(exc).__name__}: {exc}", code=1)
    finally:
        _logout(client)
    failed = any(plan.error is not None for plan in plans)
    if as_json:
        _emit(
            {
                "success": not failed,
                "folders": [plan.as_dict() for plan in plans],
                "moved": sum(len(plan.moved) for plan in plans),
            }
        )
    else:
        for plan in plans:
            for line in describe_rescue(plan):
                click.echo(line)
    if failed:
        sys.exit(1)


COMMANDS = [notices_group]

# EOF
