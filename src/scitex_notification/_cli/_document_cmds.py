#!/usr/bin/env python3
"""CLI: send and receive documents by PDF or FAX (``document <verb>``)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click


def _emit(payload) -> None:
    click.echo(json.dumps(payload, ensure_ascii=False, indent=2))


def _fail(exc: Exception, code: int = 2) -> None:
    _emit({"success": False, "error": f"{type(exc).__name__}: {exc}"})
    sys.exit(code)


_TRANSPORT = click.option(
    "--transport",
    type=click.Choice(["pdf", "fax"]),
    default=None,
    help="pdf (contract-free) or fax; default: the profile's",
)


@click.group("document")
def document_group():
    """Send and receive documents by PDF (email/drop folder) or FAX."""


@document_group.command("send")
@click.argument("to", required=False)
@click.argument("files", nargs=-1, type=click.Path(exists=True, dir_okay=False))
@click.option("--text", default=None, help="text set as pages (Japanese OK)")
@click.option("--text-file", type=click.Path(exists=True, dir_okay=False))
@_TRANSPORT
@click.option("--profile", default=None, help="configured document profile")
@click.option("--backend", default=None, help="override the profile's backend")
@click.option("--dry-run", is_flag=True, help="render and record only (the default)")
@click.option(
    "-y", "--yes", is_flag=True, help="send for real; without it only render and record"
)
@click.option("--cover-to", default="", help="recipient name on the cover sheet")
@click.option("--cover-subject", default="", help="subject on the cover sheet")
@click.option("--cover-message", default="", help="message on the cover sheet")
@click.option("--no-cover", is_flag=True, help="send without a cover sheet")
def send_cmd(to, files, text, text_file, transport, profile, backend, dry_run, yes,
             cover_to, cover_subject, cover_message, no_cover):  # fmt: skip
    """Render and send TO (FAX number, email address or drop label) FILES.

    A dry run (render and record only) unless --yes.

    \b
    Examples:
      scitex-notification document send 03-1234-5678 order.pdf --transport fax
      scitex-notification document send a@example.org --text "請求書を送付します" --profile office --yes
    """
    from .._documents import send_document

    if text_file:
        text = (text or "") + Path(text_file).read_text(encoding="utf-8")
    cover = False if no_cover else {
        "to_name": cover_to, "subject": cover_subject, "message": cover_message}  # fmt: skip
    try:
        job = send_document(
            to, list(files), text=text, cover=cover, transport=transport,
            profile=profile, backend=backend if yes and not dry_run else "dry-run",
        )  # fmt: skip
    except (ValueError, RuntimeError, OSError) as exc:
        _fail(exc)
    _emit({"success": job["status"] not in ("failed", "suppressed"), "job": job})
    if job["status"] == "suppressed":
        sys.exit(1)


@document_group.command("receive")
@click.argument("source", type=click.Path(exists=True))
@_TRANSPORT
@click.option(
    "--processed-dir", type=click.Path(), help="move ingested drop files here"
)
@click.option("--no-store", is_flag=True, help="do not keep copies in the store")
def receive_cmd(source, transport, processed_dir, no_store):
    """Ingest PDFs/TIFFs from a drop folder, a Maildir/mbox or an .eml file.

    \b
    Examples:
      scitex-notification document receive ~/fax-inbox --transport fax
      scitex-notification document receive message.eml
    """
    from .._documents import receive_documents

    kwargs = {"store": not no_store}
    if processed_dir and Path(source).is_dir():
        kwargs["processed_dir"] = processed_dir
    try:
        documents = receive_documents(source, transport=transport or "pdf", **kwargs)
    except (ValueError, RuntimeError, OSError) as exc:
        _fail(exc)
    _emit({"success": True, "documents": [d.to_dict() for d in documents]})


@document_group.command("show-status")
@click.argument("job_id")
@click.option("--no-refresh", is_flag=True, help="do not poll the provider")
@click.option("--json", "as_json", is_flag=True, help="JSON output (always JSON)")
def show_status_cmd(job_id, no_refresh, as_json):
    """Show a job; unfinished provider jobs are polled.

    \b
    Example:
      scitex-notification document show-status fax-20261215T010203Z-1a2b3c4d
    """
    from .._documents import get_document_status

    try:
        job = get_document_status(job_id, refresh=not no_refresh)
    except (ValueError, RuntimeError, OSError) as exc:
        _fail(exc)
    _emit({"success": True, "job": job})


@document_group.command("list-jobs")
@click.option("--limit", default=20, show_default=True, type=int)
@click.option("--json", "as_json", is_flag=True, help="JSON output (always JSON)")
def list_jobs_cmd(limit, as_json):
    """List recent jobs of both transports, newest first.

    \b
    Example:
      scitex-notification document list-jobs --limit 5
    """
    from .._documents import list_document_jobs

    _emit({"success": True, "jobs": list_document_jobs(limit)})


@document_group.command("show-profile")
@click.argument("name", required=False)
@_TRANSPORT
@click.option("--json", "as_json", is_flag=True, help="JSON output (always JSON)")
def show_profile_cmd(name, transport, as_json):
    """Show the resolved profile (secret values are never shown).

    \b
    Example:
      scitex-notification document show-profile --transport fax
    """
    from .._documents import get_transport_profile

    try:
        profile = get_transport_profile(name, transport=transport)
    except (ValueError, RuntimeError) as exc:
        _fail(exc)
    _emit({"success": True, "profile": profile.describe()})


@document_group.command("check-number")
@click.argument("number")
def check_number_cmd(number):
    """Validate a FAX number (E.164 or Japanese domestic).

    \b
    Example:
      scitex-notification document check-number 03-1234-5678
    """
    from .._documents import FaxNumberError, parse_fax_number

    try:
        parsed = parse_fax_number(number)
    except FaxNumberError as exc:
        _fail(exc)
    national = parsed.national if parsed.country_code == "81" else None
    _emit({"success": True, "e164": parsed.e164, "country_code": parsed.country_code,
           "national": national})  # fmt: skip


COMMANDS = [document_group]

# EOF
