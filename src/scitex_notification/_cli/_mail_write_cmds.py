#!/usr/bin/env python3
"""CLI: organise a mailbox (move, trash, flag, draft-create). Never sends, never expunges.

Every command is a DRY RUN unless ``--apply`` is given; an applied command
appends one line to the 0600 audit log
(``~/.scitex/notification/runtime/mail-writes/audit.jsonl``).
"""

from __future__ import annotations

import click

from ._mail_cmds import _ACCOUNT, _JSON, _finish, _run


def _apply_options(func):
    func = click.option(
        "-y", "--yes", is_flag=True, help="accepted for convention; there is no prompt"
    )(func)
    func = click.option(
        "--dry-run", is_flag=True, help="plan only (the default without --apply)"
    )(func)
    func = click.option(
        "--apply", is_flag=True, help="perform the write (default: dry run)"
    )(func)
    return func


def _source(func):
    func = click.option(
        "--uid", type=int, required=True, help="message UID in --folder"
    )(func)
    func = click.option(
        "--folder", required=True, help="source folder (display name or \\Role)"
    )(func)
    return func


def _human(r):
    plan = r["plan"]
    state = "APPLIED" if r.get("applied") else "DRY RUN (add --apply)"
    click.echo(
        f"{state}: {plan['op']}  {plan.get('folder', '')}#{plan.get('uid', '')}  | {plan.get('subject', '')}"
    )
    for key in ("to", "method", "set", "clear", "note"):
        if plan.get(key):
            click.echo(f"  {key}: {plan[key]}")
    for key in ("uid", "flags_after", "still_in_source", "audit_log"):
        if key in r:
            click.echo(f"  {key}: {r[key]}")


def _write(operation, account, apply, dry_run, as_json, **kwargs):
    if apply and dry_run:
        raise click.UsageError("--apply and --dry-run are exclusive")
    _finish(_run(operation, account, apply=bool(apply), **kwargs), as_json, _human)


def register(group) -> None:
    """Attach the mailbox write commands to the ``email`` group."""

    @group.command("move")
    @_ACCOUNT
    @_source
    @click.option(
        "--to", "to", required=True, help="destination folder (display name or \\Role)"
    )
    @_apply_options
    @_JSON
    def move_cmd(account, folder, uid, to, apply, dry_run, yes, as_json):
        """Move one message to another folder (UID MOVE; COPY only if MOVE is unsupported).

        \b
        Examples:
          scitex-notification email move --folder INBOX --uid 15832 --to 'INBOX/KKJ/AIST'
          scitex-notification email move --folder INBOX --uid 15832 --to 'INBOX/KKJ/AIST' --apply
        """
        _write("move", account, apply, dry_run, as_json, folder=folder, uid=uid, to=to)

    @group.command("trash")
    @_ACCOUNT
    @_source
    @_apply_options
    @_JSON
    def trash_cmd(account, folder, uid, apply, dry_run, yes, as_json):
        """'Delete' one message: MOVE it to the \\Trash folder (never expunged).

        \b
        Examples:
          scitex-notification email trash --folder Drafts --uid 12
          scitex-notification email trash --folder Drafts --uid 12 --apply
        """
        _write("trash", account, apply, dry_run, as_json, folder=folder, uid=uid)

    @group.command("flag")
    @_ACCOUNT
    @_source
    @click.option(
        "--set",
        "set_flags",
        multiple=True,
        help="\\Seen, \\Flagged, \\Answered or a keyword (repeatable)",
    )
    @click.option(
        "--clear", "clear_flags", multiple=True, help="flag to clear (repeatable)"
    )
    @_apply_options
    @_JSON
    def flag_cmd(
        account, folder, uid, set_flags, clear_flags, apply, dry_run, yes, as_json
    ):
        """Set or clear flags / read status of one message (\\Deleted is refused).

        \b
        Examples:
          scitex-notification email flag --folder INBOX --uid 15832 --set '\\Flagged' --apply
          scitex-notification email flag --folder INBOX --uid 15832 --clear '\\Seen' --apply
        """
        _write(
            "flag",
            account,
            apply,
            dry_run,
            as_json,
            folder=folder,
            uid=uid,
            set_flags=list(set_flags),
            clear_flags=list(clear_flags),
        )

    @group.command("draft-create")
    @_ACCOUNT
    @click.option(
        "--to", "to", required=True, help="recipient address(es), comma separated"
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
        type=click.Path(exists=True, dir_okay=False),
        help="PNG/JPEG/WebP (inline), PDF, ZIP, DOCX/XLSX/PPTX, DOC/XLS/PPT (repeatable)",
    )
    @click.option(
        "--in-reply-to", help="parent Message-ID <local@domain> (makes a reply)"
    )
    @click.option(
        "--references", multiple=True, help="parent's References IDs (repeatable)"
    )
    @click.option("--draft-id", help="stable X-SciTeX-Draft-Id")
    @click.option("--from-name", help="display name for the From header")
    @_apply_options
    @_JSON
    def draft_create_cmd(
        account,
        to,
        subject,
        body_file,
        attach,
        in_reply_to,
        references,
        draft_id,
        from_name,
        apply,
        dry_run,
        yes,
        as_json,
    ):
        """Create a draft in the \\Drafts folder (APPEND with \\Draft). Nothing is sent.

        \b
        Examples:
          scitex-notification email draft-create --to a@example.org --subject 'Re: 見積' \\
              --body-file reply.txt --attach quote.pdf --attach data.zip
          scitex-notification email draft-create --to a@example.org --subject Hi \\
              --body-file body.txt --in-reply-to '<id@example.org>' --apply
        """
        _write(
            "draft-create",
            account,
            apply,
            dry_run,
            as_json,
            to=to,
            subject=subject,
            body_file=body_file,
            attachments=list(attach) or None,
            in_reply_to=in_reply_to,
            references=list(references) or None,
            draft_id=draft_id,
            from_name=from_name,
        )


# EOF
