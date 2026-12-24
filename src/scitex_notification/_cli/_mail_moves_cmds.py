#!/usr/bin/env python3
"""CLI: move mails that a plan file names one by one, between two pinned folders.

The mailbox and both folders come from the environment only, so a launcher can
pin them; a caller supplies the plan and the run mode:

  SCITEX_NOTIFICATION_MOVES_USER         mailbox address
  SCITEX_NOTIFICATION_MOVES_PASSWORD     read once, then removed from the environment
  SCITEX_NOTIFICATION_MOVES_IMAP_HOST    IMAP server (implicit TLS)
  SCITEX_NOTIFICATION_MOVES_IMAP_PORT    default 993
  SCITEX_NOTIFICATION_MOVES_IMAP_TLS     "0" allowed only for a loopback host (tests)
  SCITEX_NOTIFICATION_MOVES_SOURCE       the one folder mails may leave
  SCITEX_NOTIFICATION_MOVES_DESTINATION  the one folder they may enter
  SCITEX_NOTIFICATION_MOVES_CREATE       "1": make that folder if it does not exist
  SCITEX_NOTIFICATION_MOVES_LOG          log (0600); default
                                         ~/.scitex/notification/runtime/mail-moves/moves-log.jsonl

The plan is a CSV file with the columns ``raw_folder`` (must be the source),
``uidvalidity``, ``uid`` and ``tag`` (``move``, or empty = leave this mail);
other columns are ignored.
"""

from __future__ import annotations

import csv
import imaplib
import json
import os
import sys
from pathlib import Path

import click

from ._mail_tags_cmds import PlanError, _options, read_plan

ENV = "SCITEX_NOTIFICATION_MOVES_"


def _emit(payload: dict) -> None:
    click.echo(json.dumps(payload, ensure_ascii=False, indent=2))


def _fail(message: str, code: int = 2) -> None:
    _emit({"success": False, "error": message})
    sys.exit(code)


def _identity() -> dict:
    password = os.environ.pop(ENV + "PASSWORD", None)
    names = ("USER", "IMAP_HOST", "SOURCE", "DESTINATION")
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
    default = Path.home() / ".scitex/notification/runtime/mail-moves"
    return Path(os.environ.get(ENV + "LOG") or default / "moves-log.jsonl")


@click.group("mail-moves")
def mail_moves_group():
    """Move named mails between two pinned folders; nothing is deleted."""


@mail_moves_group.command("apply")
@_options
def apply_cmd(plan_file, dry_run, yes, limit, as_json):
    """Move the mails of PLAN_FILE. A dry run unless --yes.

    \b
    Examples:
      scitex-notification mail-moves apply plan.csv
      scitex-notification mail-moves apply plan.csv --yes --limit 1
    """
    from .._imap_drafts import connect_drafts_imap
    from .._mail_moves import MoveRefused, describe_move, move_mails

    ident, really = _identity(), yes and not dry_run
    try:
        wanted = read_plan(plan_file, ident["SOURCE"], {"move"})
        if any(folder != ident["SOURCE"] for folder, _, _ in wanted):
            raise PlanError(f"a folder other than {ident['SOURCE']}")
        if not wanted:
            raise PlanError("no mail is marked with move")
    except (PlanError, OSError, UnicodeDecodeError, csv.Error) as exc:
        _fail(f"plan: {exc}")
    ((folder, validity, _), uids) = next(iter(wanted.items()))
    client = None
    try:
        client = connect_drafts_imap(
            ident["IMAP_HOST"],
            ident["port"],
            ident["USER"],
            ident["password"],
            tls=ident["tls"],
        )
        plan = move_mails(
            client,
            folder=folder,
            destination=ident["DESTINATION"],
            uids=uids,
            uidvalidity=validity,
            apply=really,
            limit=limit,
            log_path=_log_path(),
            create=os.environ.get(ENV + "CREATE", "").strip() == "1",
        )
    except (MoveRefused, PermissionError) as exc:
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
        _emit({"success": not plan.error, **plan.as_dict()})
    else:
        click.echo(describe_move(plan))
    if plan.error:
        sys.exit(1)


COMMANDS = [mail_moves_group]

# EOF
