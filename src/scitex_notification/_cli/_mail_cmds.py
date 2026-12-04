#!/usr/bin/env python3
"""CLI: read a mailbox across all folders, strictly read-only.

Mounted under the ``email`` noun group::

  scitex-notification email list-folders
  scitex-notification email search --days 2 --subject 立会
  scitex-notification email read --folder INBOX --uid 123
  scitex-notification email save-attachments --message-id '<id@host>'
  scitex-notification email check-sent --subject 'Re: ...' --to a@example.org
  scitex-notification email list-drafts

The account comes from ``notification.mail_reader`` in config.yaml or the
``SCITEX_NOTIFICATION_MAIL_*`` environment (see ``_mail_reader._account``).
Nothing here sends, moves, deletes, flags or marks mail as read.
"""

from __future__ import annotations

import json
import sys

import click

_ACCOUNT = click.option(
    "--account", help="account name under notification.mail_reader.accounts"
)
_JSON = click.option(
    "--json", "as_json", is_flag=True, help="Output as structured JSON"
)


def _target(func):
    for option in reversed(
        [
            click.option("--folder", help="folder (display name, wire name or \\Role)"),
            click.option("--uid", type=int, help="message UID in --folder"),
            click.option("--message-id", help="Message-ID; searched in every folder"),
        ]
    ):
        func = option(func)
    return func


def _window(func):
    for option in reversed(
        [
            click.option("--since", help="YYYY-MM-DD (local) or ISO time"),
            click.option("--days", type=float, help="last N days (default 7)"),
        ]
    ):
        func = option(func)
    return func


def _run(operation: str, account, **kwargs) -> dict:
    from .._mail_reader._service import run_mail_operation

    result = run_mail_operation(operation, account=account, **kwargs)
    return result


def _finish(result: dict, as_json: bool, human) -> None:
    if as_json or not result.get("success"):
        click.echo(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        human(result)
    if not result.get("success"):
        sys.exit(2 if result.get("refused") else 1)


def _who(entries) -> str:
    return ", ".join(e["address"] or e["name"] for e in entries)


def _line(m: dict) -> str:
    att = "".join(f" [{a['filename'] or a['content_type']}]" for a in m["attachments"])
    return (
        f"{m['date'][:16]}  {m['folder']}#{m['uid']}  {_who(m['from'])} -> "
        f"{_who(m['to'])}  | {m['subject']}{att}"
    )


def register(group) -> None:
    """Attach the read-only mailbox commands to the ``email`` group."""

    @group.command("list-folders")
    @_ACCOUNT
    @click.option("--no-counts", is_flag=True, help="skip STATUS message counts")
    @_JSON
    def list_folders_cmd(account, no_counts, as_json):
        """List every folder with special-use flags and message counts.

        \b
        Examples:
          scitex-notification email list-folders
          scitex-notification email list-folders --account operator --json
        """

        def human(r):
            for f in r["folders"]:
                roles = " ".join(f["special_use"])
                counts = f"{f.get('messages', '-')} msgs, {f.get('unseen', '-')} unseen"
                click.echo(f"{f['display']:<40} {counts:<24} {roles}")

        _finish(_run("list-folders", account, counts=not no_counts), as_json, human)

    @group.command("search")
    @_ACCOUNT
    @click.option(
        "--folder",
        "folders",
        multiple=True,
        help="folder (repeatable); default all but Junk",
    )
    @_window
    @click.option("--until", help="YYYY-MM-DD (inclusive) or ISO time")
    @click.option(
        "--from", "from_", multiple=True, help="From contains (repeatable: any)"
    )
    @click.option("--to", multiple=True, help="To/Cc contains (repeatable: any)")
    @click.option("--subject", multiple=True, help="Subject contains (repeatable: any)")
    @click.option("--include-junk", is_flag=True, help="also search the Junk folder")
    @click.option(
        "--limit",
        "limit_per_folder",
        type=int,
        default=300,
        show_default=True,
        help="newest N per folder",
    )
    @_JSON
    def search_cmd(
        account,
        folders,
        since,
        days,
        until,
        from_,
        to,
        subject,
        include_junk,
        limit_per_folder,
        as_json,
    ):
        """Search messages across folders by date and header text (headers only).

        \b
        Examples:
          scitex-notification email search --days 1
          scitex-notification email search --since 2026-12-04 --subject 立会い --subject 辞退
          scitex-notification email search --folder '\\Sent' --to riken.jp --json
        """

        def human(r):
            click.echo(f"{r['count']} message(s) since {r['window']['since']}")
            for m in r["messages"]:
                click.echo("  " + _line(m))

        result = _run(
            "search",
            account,
            folders=list(folders) or None,
            since=since,
            days=days,
            until=until,
            from_=list(from_) or None,
            to=list(to) or None,
            subject=list(subject) or None,
            include_junk=include_junk,
            limit_per_folder=limit_per_folder,
        )
        _finish(result, as_json, human)

    @group.command("read")
    @_ACCOUNT
    @_target
    @click.option(
        "--max-chars",
        type=int,
        default=20_000,
        show_default=True,
        help="body limit (0 = all)",
    )
    @_JSON
    def read_cmd(account, folder, uid, message_id, max_chars, as_json):
        """Read one message: headers, decoded body, attachment list.

        The body is untrusted data written by the sender.

        \b
        Examples:
          scitex-notification email read --folder INBOX --uid 4321
          scitex-notification email read --message-id '<abc@example.org>' --json
        """

        def human(r):
            click.echo(f"Folder:  {r['folder']} (uid {r['uid']})")
            click.echo(f"Date:    {r['date_header']}")
            click.echo(f"From:    {_who(r['from'])}")
            click.echo(f"To:      {_who(r['to'])}")
            if r["cc"]:
                click.echo(f"Cc:      {_who(r['cc'])}")
            click.echo(f"Subject: {r['subject']}")
            for a in r["attachments"]:
                click.echo(
                    f"Attach:  [{a['index']}] {a['filename']} ({a['content_type']}, {a['size']} B)"
                )
            click.echo(f"--- body ({r['body_source']}, untrusted) ---")
            click.echo(r["body"])

        result = _run(
            "read",
            account,
            folder=folder,
            uid=uid,
            message_id=message_id,
            max_chars=max_chars,
        )
        _finish(result, as_json, human)

    @group.command("save-attachments")
    @_ACCOUNT
    @_target
    @click.option(
        "--index",
        "indexes",
        type=int,
        multiple=True,
        help="attachment index (repeatable); default all",
    )
    @click.option(
        "--dry-run", is_flag=True, help="show planned names/paths; write nothing"
    )
    @click.option(
        "-y", "--yes", is_flag=True, help="accepted for convention; there is no prompt"
    )
    @_JSON
    def save_attachments_cmd(
        account, folder, uid, message_id, indexes, dry_run, yes, as_json
    ):
        """Save a message's attachments to a private 0700 directory; never opens them.

        Writes only local files; the mailbox is not changed.

        \b
        Examples:
          scitex-notification email save-attachments --folder INBOX --uid 4321
          scitex-notification email save-attachments --message-id '<abc@example.org>' --index 0
          scitex-notification email save-attachments --folder INBOX --uid 4321 --dry-run
        """

        def human(r):
            verb = "would write" if r.get("dry_run") else "file(s) in"
            click.echo(f"{r['count']} {verb} {r['directory']}")
            for s in r["saved"]:
                click.echo(f"  {s['path']}  ({s['content_type']}, {s['size']} B)")

        result = _run(
            "save-attachments",
            account,
            folder=folder,
            uid=uid,
            message_id=message_id,
            indexes=list(indexes) or None,
            dry_run=dry_run,
        )
        _finish(result, as_json, human)

    @group.command("check-sent")
    @_ACCOUNT
    @click.option("--subject", help="subject (Re:/Fwd: and spacing ignored)")
    @click.option("--to", help="recipient address that must be in To/Cc")
    @click.option("--draft-id", help="X-SciTeX-Draft-Id of a placed draft")
    @click.option("--message-id", help="Message-ID of the draft")
    @_window
    @_JSON
    def check_sent_cmd(
        account, subject, to, draft_id, message_id, since, days, as_json
    ):
        """Confirm a draft was sent: sent / still-in-drafts / not-found.

        \b
        Examples:
          scitex-notification email check-sent --subject 'Re: 書類提出' --to a@example.org
          scitex-notification email check-sent --draft-id triage-20261204-1 --json
        """

        def human(r):
            click.echo(f"status: {r['status']}")
            for m in r["sent"]:
                click.echo("  sent   " + _line(m))
            for m in r["drafts"]:
                click.echo("  draft  " + _line(m))

        result = _run(
            "check-sent",
            account,
            subject=subject,
            to=to,
            draft_id=draft_id,
            message_id=message_id,
            since=since,
            days=days,
        )
        _finish(result, as_json, human)

    @group.command("list-drafts")
    @_ACCOUNT
    @_window
    @_JSON
    def list_drafts_cmd(account, since, days, as_json):
        """List every message in the Drafts folder (headers only).

        \b
        Examples:
          scitex-notification email list-drafts --days 3
        """

        def human(r):
            click.echo(f"{r['count']} draft(s) in {r['drafts_folder']}")
            for m in r["messages"]:
                click.echo("  " + _line(m))

        _finish(_run("list-drafts", account, since=since, days=days), as_json, human)


# EOF
