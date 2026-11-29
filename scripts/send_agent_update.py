#!/usr/bin/env python3
"""Compose a scitex-notification notice and send it to the operator.

Agents repeatedly hand-write the same notice JSON. This helper takes simple
CLI fields (title, questions, done/running bullets) and turns them into the
``notice`` template payload, then delegates delivery to the installed
operator client (``send.sh``), which owns the fixed sender/recipients,
the signed launcher, the notice-format check and the receipt dedupe.

No credentials are read, printed or passed here: the client resolves them
itself after validating the notice. Use ``--dry-run`` to check the payload
without contacting SMTP.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_SEND_SCRIPT = (
    Path.home()
    / ".scitex"
    / "notification"
    / "skills"
    / "ywatanabe-email-notify"
    / "scripts"
    / "send.sh"
)


def build_notice(args: argparse.Namespace) -> dict:
    """Build the ``notice`` template payload from CLI fields."""
    questions = []
    for raw in args.question or []:
        try:
            question = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"--question must be JSON: {exc}") from exc
        if not isinstance(question, dict) or not question.get("text"):
            raise ValueError("--question needs an object with a text field")
        questions.append(question)
    if args.kind:
        kind = args.kind
    elif questions:
        kind = "NEEDS-YOU"
    elif args.done:
        kind = "DONE"
    else:
        kind = "FYI"
    return {
        "kind": kind,
        "title": args.title,
        "questions": questions,
        "done": args.done or [],
        "running": args.running or [],
        "meta": {
            "agent": args.agent,
            "host": args.host or socket.gethostname(),
            "refs": args.ref or [],
        },
    }


def write_notice(data: dict, out: Path | None) -> Path:
    """Write the notice JSON with owner-only permissions."""
    if out is None:
        scratch = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
        handle, name = tempfile.mkstemp(prefix="agent-update-", suffix=".json", dir=scratch)
        out = Path(name)
        os.close(handle)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out.chmod(0o600)
    return out


def send_notice(
    data: dict,
    *,
    event_id: str,
    send_script: Path,
    out: Path | None = None,
    dry_run: bool = False,
) -> tuple[int, str]:
    """Render to JSON and hand it to the installed operator client."""
    if not Path(send_script).is_file():
        raise FileNotFoundError(f"operator notification client not installed: {send_script}")
    notice_file = write_notice(data, out)
    command = [
        str(send_script),
        "--agent",
        str(data["meta"]["agent"]),
        "--event-id",
        event_id,
        "--notice-file",
        str(notice_file),
    ]
    if dry_run:
        command.append("--dry-run")
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    output = result.stdout.strip()
    if result.stderr.strip():
        output = f"{output}\n{result.stderr.strip()}".strip()
    return result.returncode, output


DESCRIPTION = "Compose a scitex-notification notice and send it to the operator."


def build_parser() -> argparse.ArgumentParser:
    """CLI parser for the agent-update sender."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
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
    parser.add_argument("--running", action="append", metavar="LINE", help="RUNNING bullet")
    parser.add_argument("--host", help="host shown in the footer (default: hostname)")
    parser.add_argument("--ref", action="append", metavar="ID", help="card/PR id in the footer")
    parser.add_argument("--event-id", required=True, help="stable dedupe key for this notice")
    parser.add_argument(
        "--send-script",
        type=Path,
        default=DEFAULT_SEND_SCRIPT,
        help="operator client send.sh (default: installed notify skill)",
    )
    parser.add_argument("--out", type=Path, help="where to write the notice JSON")
    parser.add_argument("--dry-run", action="store_true", help="validate, never send")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Validate, compose and send one agent update."""
    args = build_parser().parse_args(argv)
    if not args.agent:
        print("error: --agent or SCITEX_CARDS_AGENT_ID is required", file=sys.stderr)
        return 2
    try:
        data = build_notice(args)
        code, output = send_notice(
            data,
            event_id=args.event_id,
            send_script=args.send_script,
            out=args.out,
            dry_run=args.dry_run,
        )
    except (ValueError, FileNotFoundError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if output:
        print(output)
    return code


if __name__ == "__main__":
    sys.exit(main())

# EOF
