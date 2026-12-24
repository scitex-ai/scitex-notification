#!/usr/bin/env python3
"""CLI: add or remove our own tags on mail that a plan file names one by one.

The mailbox, the folder tree and the tags come from the environment only, so a
launcher can pin them; a caller supplies the plan and the run mode:

  SCITEX_NOTIFICATION_TAGS_USER       mailbox address
  SCITEX_NOTIFICATION_TAGS_PASSWORD   read once, then removed from the environment
  SCITEX_NOTIFICATION_TAGS_IMAP_HOST  IMAP server (implicit TLS)
  SCITEX_NOTIFICATION_TAGS_IMAP_PORT  default 993
  SCITEX_NOTIFICATION_TAGS_IMAP_TLS   "0" allowed only for a loopback host (tests)
  SCITEX_NOTIFICATION_TAGS_ROOT       only this folder and the folders below it
  SCITEX_NOTIFICATION_TAGS_ALLOWED    the tags, separated by spaces
  SCITEX_NOTIFICATION_TAGS_LOG        log (0600); default
                                      ~/.scitex/notification/runtime/mail-tags/tags-log.jsonl

The plan is a CSV file with the columns ``raw_folder`` (the folder as the
server spells it), ``uid`` and ``tag`` (empty = leave this mail alone); other
columns are ignored.
"""

from __future__ import annotations

import csv
import imaplib
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

import click

ENV = "SCITEX_NOTIFICATION_TAGS_"


class PlanError(ValueError):
    """The plan file names something this run may not touch."""


def _emit(payload: dict) -> None:
    click.echo(json.dumps(payload, ensure_ascii=False, indent=2))


def _fail(message: str, code: int = 2) -> None:
    _emit({"success": False, "error": message})
    sys.exit(code)


def _identity() -> dict:
    password = os.environ.pop(ENV + "PASSWORD", None)
    names = ("USER", "IMAP_HOST", "ROOT", "ALLOWED")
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
    default = Path.home() / ".scitex/notification/runtime/mail-tags"
    return Path(os.environ.get(ENV + "LOG") or default / "tags-log.jsonl")


def read_plan(path: Path, root: str, allowed) -> dict[tuple[str, str], list[int]]:
    """{(folder, tag): [uid, ...]}; anything outside root or the tags is refused."""
    wanted: dict[tuple[str, str], list[int]] = defaultdict(list)
    seen = set()
    with path.open(encoding="utf-8", newline="") as stream:
        rows = csv.DictReader(stream)
        if not {"raw_folder", "uid", "tag"} <= set(rows.fieldnames or ()):
            raise PlanError("the plan needs the columns raw_folder, uid and tag")
        for number, row in enumerate(rows, 2):
            folder, tag = row["raw_folder"] or "", (row["tag"] or "").strip()
            if folder != root and not folder.startswith(root + "/"):
                raise PlanError(f"line {number}: a folder outside {root}")
            if not tag:
                continue
            if tag not in allowed:
                raise PlanError(f"line {number}: {tag!r} is not one of the tags")
            if not (row["uid"] or "").isdigit() or (folder, row["uid"]) in seen:
                raise PlanError(f"line {number}: the uid is missing or listed twice")
            seen.add((folder, row["uid"]))
            wanted[folder, tag].append(int(row["uid"]))
    return dict(wanted)


def _run(plan_file: Path, yes: bool, limit: int | None, as_json: bool, remove: bool):
    from .._imap_drafts import connect_drafts_imap
    from .._mail_tags import TagRefused, describe_tagging, tag_folder

    ident = _identity()
    try:
        wanted = read_plan(plan_file, ident["ROOT"], ident["ALLOWED"].split())
    except (PlanError, OSError, UnicodeDecodeError, csv.Error) as exc:
        _fail(f"plan: {exc}")
    client, plans, left = None, [], limit
    try:
        client = connect_drafts_imap(
            ident["IMAP_HOST"],
            ident["port"],
            ident["USER"],
            ident["password"],
            tls=ident["tls"],
        )
        for (folder, tag), uids in sorted(wanted.items()):
            if left is not None and left <= 0:
                break
            plan = tag_folder(
                client,
                folder=folder,
                keyword=tag,
                uids=uids,
                remove=remove,
                apply=yes,
                limit=left,
                log_path=_log_path(),
            )
            plans.append(plan)
            if left is not None:
                left -= len(plan.to_change)
            if plan.error:
                break
    except (TagRefused, PermissionError) as exc:
        _fail(str(exc))
    except (imaplib.IMAP4.error, OSError) as exc:
        _fail(f"IMAP error: {type(exc).__name__}: {exc}", code=1)
    finally:
        if client is not None:
            try:
                client.logout()
            except (imaplib.IMAP4.error, OSError):
                pass
    failed = any(plan.error for plan in plans)
    if as_json:
        _emit({"success": not failed, "folders": [p.as_dict() for p in plans]})
    else:
        for plan in plans:
            click.echo(describe_tagging(plan))
        count = sum(len(p.changed if yes else p.to_change) for p in plans)
        click.echo(f"total {'changed' if yes else 'to change (dry run)'}: {count}")
    if failed:
        sys.exit(1)


@click.group("mail-tags")
def mail_tags_group():
    """Our own tags on named mails; nothing is moved, deleted or marked read."""


def _options(command):
    for option in (
        click.option("--json", "as_json", is_flag=True, help="Output as JSON"),
        click.option("--limit", type=click.IntRange(1), help="only the first N mails"),
        click.option("--yes", "-y", is_flag=True, help="do it; without it, a dry run"),
        click.option("--dry-run", is_flag=True, help="plan only (the default)"),
        click.argument(
            "plan_file", type=click.Path(exists=True, dir_okay=False, path_type=Path)
        ),
    ):
        command = option(command)
    return command


@mail_tags_group.command("add")
@_options
def add_cmd(plan_file, dry_run, yes, limit, as_json):
    """Add the tags of PLAN_FILE. A dry run unless --yes.

    \b
    Examples:
      scitex-notification mail-tags add plan.csv
      scitex-notification mail-tags add plan.csv --yes --limit 1
    """
    _run(plan_file, yes and not dry_run, limit, as_json, remove=False)


@mail_tags_group.command("remove")
@_options
def remove_cmd(plan_file, dry_run, yes, limit, as_json):
    """Take the tags of PLAN_FILE off again. A dry run unless --yes.

    \b
    Example:
      scitex-notification mail-tags remove plan.csv --yes
    """
    _run(plan_file, yes and not dry_run, limit, as_json, remove=True)


COMMANDS = [mail_tags_group]

# EOF
