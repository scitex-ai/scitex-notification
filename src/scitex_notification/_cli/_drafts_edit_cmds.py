#!/usr/bin/env python3
"""CLI: move drafts to Trash and set the Cc of one (`drafts trash`, `drafts set-cc`).

Both are a dry run unless --yes. Neither sends mail, and neither removes a
message for good: the only destination of a move is the Trash folder. The
mailbox identity comes from the environment, as for the other drafts verbs
(:mod:`._drafts_cmds`).
"""

from __future__ import annotations

import imaplib
import sys
import zoneinfo

import click

from ._drafts_cmds import (
    DISPLAY_TZ,
    ENV,
    _connect,
    _emit,
    _fail,
    _identity,
    _log_path,
    _send_later_marker,
    drafts_group,
)


def _logout(client) -> None:
    if client is not None:
        try:
            client.logout()
        except (imaplib.IMAP4.error, OSError):
            pass


def _local_time(schedule: dict | None) -> str:
    """The Send Later marker in the display time zone, or ``""``."""
    return _send_later_marker(schedule, zoneinfo.ZoneInfo(DISPLAY_TZ)).strip()


_MAILBOX = click.option(
    "--mailbox", required=True, help="Drafts folder as `drafts list` names it"
)
_DRY_RUN = click.option(
    "--dry-run", is_flag=True, help="plan only; nothing changes (the default)"
)
_UIDVALIDITY = click.option(
    "--uidvalidity",
    type=int,
    default=None,
    help="refuse unless the folder still has this UIDVALIDITY (from a dry run)",
)
_SEND_LATER_FOLDER = click.option(
    "--send-later-folder",
    envvar=ENV + "SEND_LATER_FOLDER",
    default="Send Later",
    show_default=True,
    help="Send Later's subfolder of Drafts, allowed too; '' to exclude it",
)


@drafts_group.command("trash")
@_MAILBOX
@click.option(
    "--uid",
    "uids",
    required=True,
    multiple=True,
    type=int,
    help="UID as `drafts list` shows it (repeatable)",
)
@_DRY_RUN
@click.option("--yes", "-y", "yes", is_flag=True, help="move; without it, a dry run")
@_UIDVALIDITY
@_SEND_LATER_FOLDER
def trash_cmd(mailbox, uids, dry_run, yes, uidvalidity, send_later_folder):
    """Move drafts to the Trash folder; nothing is deleted for good.

    The source is the Drafts folder or its Send Later subfolder only, the
    destination the server's Trash folder only. A dry run unless --yes (and
    --dry-run wins over it): it prints each message's UID, To, Cc, Subject
    and Send Later time. The move is UID MOVE (on a server without it: copy,
    then expunge of those UIDs only); Trash is never emptied and no folder is
    expunged as a whole. A draft naming a protected address is refused.
    Prints JSON. Exit 2: refused; 1: IMAP error or a move that could not be
    verified.

    \b
    Examples:
      scitex-notification drafts trash --mailbox Drafts --uid 816
      scitex-notification drafts trash --mailbox 'Drafts/Send Later' \\
          --uid 2 --uid 3 --uidvalidity 1700000000 --yes
    """
    from .._imap_drafts import DraftRefused, trash_drafts

    apply = yes and not dry_run
    ident = _identity(need_password=True)
    client = None
    try:
        client = _connect(ident)
        result = trash_drafts(
            client,
            mailbox,
            uids,
            apply=apply,
            log_path=_log_path(),
            send_later_folder=send_later_folder,
            uidvalidity=uidvalidity,
        )
    except (DraftRefused, PermissionError) as exc:
        _fail(str(exc))
    except (imaplib.IMAP4.error, OSError) as exc:
        _fail(f"IMAP error: {type(exc).__name__}: {exc}", code=1)
    finally:
        _logout(client)
    for message in result["messages"]:
        message["send_later_local"] = _local_time(message["send_later"])
    success = result.get("verified", True)
    _emit({"success": success, "dry_run": not apply, **result})
    if not success:
        sys.exit(1)


@drafts_group.command("set-cc")
@_MAILBOX
@click.option("--uid", required=True, type=int, help="UID as `drafts list` shows it")
@click.option(
    "--cc",
    "cc",
    required=True,
    multiple=True,
    help="the new Cc: addr@host or 'Name <addr@host>'; comma separated, repeatable",
)
@_DRY_RUN
@click.option("--yes", "-y", "yes", is_flag=True, help="change; without it, a dry run")
@_UIDVALIDITY
@_SEND_LATER_FOLDER
def set_cc_cmd(mailbox, uid, cc, dry_run, yes, uidvalidity, send_later_folder):
    """Set the Cc header of one draft; its body and schedule stay as they are.

    Works on a draft in the Drafts folder or its Send Later subfolder, also
    one already scheduled with Send Later. A dry run unless --yes (and
    --dry-run wins over it): it prints To, Cc and the Send Later time before
    and after. With --yes a copy with only the Cc header changed is appended
    to the same folder, read back and checked, and the original is then
    moved to Trash. Nothing is sent, and no X-Send-Later header is added or
    changed: this cannot schedule or reschedule a message. A draft Send
    Later sends within 10 minutes is refused. Prints JSON. Exit 2: refused;
    1: IMAP error, or a change that stopped half way (both copies remain).

    \b
    Examples:
      scitex-notification drafts set-cc --mailbox 'Drafts/Send Later' --uid 2 \\
          --cc office@example.org
      scitex-notification drafts set-cc --mailbox Drafts --uid 816 \\
          --cc 'a@example.org, Bob <b@example.org>' --yes
    """
    from .._imap_drafts import DraftRefused, set_draft_cc

    apply = yes and not dry_run
    ident = _identity(need_password=True)
    client = None
    try:
        client = _connect(ident)
        result = set_draft_cc(
            client,
            mailbox,
            uid,
            list(cc),
            apply=apply,
            log_path=_log_path(),
            send_later_folder=send_later_folder,
            uidvalidity=uidvalidity,
        )
    except (DraftRefused, PermissionError) as exc:
        _fail(str(exc))
    except (imaplib.IMAP4.error, OSError) as exc:
        _fail(f"IMAP error: {type(exc).__name__}: {exc}", code=1)
    finally:
        _logout(client)
    for side in ("before", "after"):
        result[side]["send_later_local"] = _local_time(result[side]["send_later"])
    success = not apply or bool(result.get("replaced"))
    _emit({"success": success, "dry_run": not apply, **result})
    if not success:
        sys.exit(1)


# EOF
