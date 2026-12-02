#!/usr/bin/env python3
"""Compose and deliver an operator notice from simple agent-update fields.

The notice template itself owns the layout rules. This module only maps
fields (title, questions, bullets, metadata) to template data and hands the
result to the installed operator client, which owns the fixed sender, the
recipients, the signed launcher, receipts and dedupe. No credential is read
or logged here.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import tempfile
from pathlib import Path
from typing import Mapping, Sequence

import scitex_logging as slogging

from ._attachments import check_attachments
from ._local_config import AgentUpdateConfig, load_agent_update_config
from ._templates import MessageFormatError, render_template

log = slogging.getLogger(__name__)


def build_agent_notice(
    *,
    title: str,
    agent: str | None = None,
    questions: list[dict] | None = None,
    done: list[str] | None = None,
    running: list[str] | None = None,
    host: str | None = None,
    refs: list[str] | None = None,
    kind: str | None = None,
    config: AgentUpdateConfig | None = None,
) -> dict:
    """Return ``notice`` template data; infer KIND when not given."""
    config = config or load_agent_update_config()
    agent = agent or config.agent
    if not agent or not title:
        raise ValueError("agent and title are required")
    normalized = []
    for question in questions or []:
        if not isinstance(question, Mapping) or not question.get("text"):
            raise ValueError("every question needs a text field")
        normalized.append(dict(question))
    if kind is None:
        kind = "NEEDS-YOU" if normalized else ("DONE" if done else "FYI")
    return {
        "kind": kind,
        "title": title,
        "questions": normalized,
        "done": list(done or []),
        "running": list(running or []),
        "meta": {
            "agent": str(agent),
            "host": host or config.host or socket.gethostname(),
            "refs": list(refs or config.refs),
        },
    }


def write_notice(data: dict, out: Path | None = None) -> Path:
    """Write notice JSON with owner-only permissions."""
    if out is None:
        scratch = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
        handle, name = tempfile.mkstemp(
            prefix="agent-update-", suffix=".json", dir=scratch
        )
        os.close(handle)
        out = Path(name)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    out.chmod(0o600)
    return out


def _client_status(output: str) -> dict:
    """Parse the client's JSON line; ignore its informational log lines."""
    for line in output.splitlines():
        if line.lstrip().startswith("{"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    return {}


def deliver_agent_notice(
    data: dict,
    *,
    event_id: str,
    send_script: Path | str | None = None,
    out: Path | None = None,
    dry_run: bool | None = None,
    config: AgentUpdateConfig | None = None,
    runner=None,
    attachments: Sequence[Path | str] | None = None,
) -> dict:
    """Validate with the template, then call the installed operator client.

    Returns a result envelope: ``success``, ``status``, ``subject``,
    ``recipients``, ``receipt``, ``notice_file`` and (on failure) ``error``.
    ``dry_run=True`` never contacts SMTP. ``attachments`` (file paths:
    PNG/JPEG/WebP images shown inline, PDFs attached) are checked here with
    :func:`~scitex_notification.check_attachments`, then passed to the client
    as ``--attach PATH``; the client applies its own path policy.
    """
    config = config or load_agent_update_config()
    if not event_id:
        raise ValueError("event_id is required for dedupe")
    if ":" not in event_id:
        event_id = f"{config.event_prefix}:{event_id}"
    configured = send_script or config.send_script
    if not configured:
        raise ValueError(
            "no send script configured: set notification.agent_update.send_script "
            "or pass --send-script"
        )
    client = Path(configured)
    if not client.is_file():
        raise FileNotFoundError(f"operator notification client not installed: {client}")
    effective_dry_run = config.dry_run if dry_run is None else dry_run
    paths = [Path(p).expanduser().resolve() for p in attachments or []]
    if paths:
        check_attachments(paths)  # fail before the client starts
    subject, _body = render_template("notice", data)
    notice_file = write_notice(data, out)
    command = [
        str(client),
        "--agent",
        str(data["meta"]["agent"]),
        "--event-id",
        event_id,
        "--notice-file",
        str(notice_file),
    ]
    for path in paths:
        command += ["--attach", str(path)]
    if effective_dry_run:
        command.append("--dry-run")
    run = runner or (
        lambda argv: subprocess.run(argv, capture_output=True, text=True, check=False)
    )
    result = run(command)
    output = "\n".join(part for part in (result.stdout, result.stderr) if part.strip())
    status = _client_status(output)
    envelope = {
        "success": result.returncode == 0,
        "status": status.get("status", "unknown"),
        "subject": subject,
        "recipients": status.get("recipients", {}),
        "receipt": status.get("receipt"),
        "notice_file": str(notice_file),
    }
    if result.returncode != 0:
        envelope["error"] = output.strip()
    return envelope


MAIN_DESCRIPTION = "Compose and send one agent update notice."


def main(argv: list[str] | None = None) -> int:
    """Argparse entry point for the standalone helper script."""
    parser = argparse.ArgumentParser(description=MAIN_DESCRIPTION)
    parser.add_argument("--title", required=True, help="one-line notice subject")
    parser.add_argument(
        "--agent",
        default=os.environ.get("SCITEX_CARDS_AGENT_ID"),
        help="agent name (default: SCITEX_CARDS_AGENT_ID)",
    )
    parser.add_argument(
        "--kind",
        choices=("NEEDS-YOU", "DONE", "STOPPED", "FYI"),
        help="notice kind (default: from questions/done)",
    )
    parser.add_argument(
        "--question",
        action="append",
        metavar="JSON",
        help='{"text": "...", "options": ["A", "B"], "recommend": "A"}',
    )
    parser.add_argument("--done", action="append", metavar="LINE", help="DONE bullet")
    parser.add_argument(
        "--running", action="append", metavar="LINE", help="RUNNING bullet"
    )
    parser.add_argument("--host", help="host shown in the footer (default: hostname)")
    parser.add_argument(
        "--ref", action="append", metavar="ID", help="card/PR id in the footer"
    )
    parser.add_argument(
        "--event-id", required=True, help="stable dedupe key for this notice"
    )
    parser.add_argument(
        "--send-script",
        type=Path,
        default=None,
        help="operator client send.sh (default: notification.agent_update config)",
    )
    parser.add_argument(
        "--attach",
        action="append",
        type=Path,
        metavar="PATH",
        help="PNG/JPEG/WebP (shown inline) or PDF (attached); repeatable",
    )
    parser.add_argument("--out", type=Path, help="where to write the notice JSON")
    parser.add_argument("--config", type=Path, help="config.yaml override")
    parser.add_argument("--dry-run", action="store_true", help="validate, never send")
    args = parser.parse_args(argv)
    config = load_agent_update_config(args.config)
    try:
        questions = []
        for raw in args.question or []:
            try:
                questions.append(json.loads(raw))
            except json.JSONDecodeError as exc:
                raise ValueError(f"--question must be JSON: {exc}") from exc
        data = build_agent_notice(
            title=args.title,
            agent=args.agent or config.agent,
            questions=questions,
            done=args.done,
            running=args.running,
            host=args.host,
            refs=args.ref,
            kind=args.kind,
            config=config,
        )
        result = deliver_agent_notice(
            data,
            event_id=args.event_id,
            send_script=args.send_script,
            out=args.out,
            dry_run=True if args.dry_run else None,
            config=config,
            attachments=args.attach,
        )
    except (ValueError, FileNotFoundError, OSError, MessageFormatError) as exc:
        log.error(f"error: {exc}")
        return 2
    slogging.getPlainConsole(__name__).emit(json.dumps(result, ensure_ascii=False))
    return 0 if result["success"] else 1


# EOF
