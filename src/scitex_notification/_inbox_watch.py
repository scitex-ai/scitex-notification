#!/usr/bin/env python3
"""Read-only watcher for an agent's operator-reply inbox.

The signed notification client's ``inbox`` mode owns IMAP credentials and
read-only fetching (EXAMINE / BODY.PEEK). This module only runs that client
for a named agent, classifies the ``status:`` lines it prints, and can emit a
cron line. It never sends, replies, moves, deletes or flags mail.
"""

from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ._local_config import read_config_section

ENV_PREFIX = "SCITEX_NOTIFICATION_AGENT_INBOX_"
TRUSTED_STATUS = "operator reply to our notification"
SECTION = "agent_inbox_watch"


@dataclass(frozen=True)
class AgentInboxWatchConfig:
    """Defaults for the read-only inbox watcher (no host paths baked in)."""

    agent: str | None = None
    inbox_script: Path | None = None
    minutes: int = 5
    since: str | None = None


def load_agent_inbox_watch_config(config_path=None) -> AgentInboxWatchConfig:
    """Read local config and namespaced env overrides for the watcher."""
    merged = read_config_section(SECTION, config_path)
    agent = os.environ.get(ENV_PREFIX + "AGENT") or merged.get("agent")
    script = os.environ.get(ENV_PREFIX + "INBOX_SCRIPT") or merged.get("inbox_script")
    since = os.environ.get(ENV_PREFIX + "SINCE") or merged.get("since")
    raw_minutes = os.environ.get(ENV_PREFIX + "MINUTES", merged.get("minutes", 5))
    try:
        minutes = int(str(raw_minutes))
    except (TypeError, ValueError):
        minutes = 5
    return AgentInboxWatchConfig(
        agent=str(agent) if agent else None,
        inbox_script=Path(script).expanduser() if script else None,
        minutes=minutes,
        since=str(since) if since else None,
    )


def _classify(output: str) -> tuple[list[str], list[str]]:
    """Split client output into trusted replies and other status lines."""
    trusted: list[str] = []
    other: list[str] = []
    block: list[str] = []
    for line in output.splitlines() + [""]:
        if line.startswith("status:"):
            status = line.split(":", 1)[1].strip()
            text = "\n".join(block).strip()
            (trusted if status == TRUSTED_STATUS else other).append(text or status)
            block = []
        elif line.strip():
            block.append(line)
    return trusted, other


def check_agent_inbox(
    *,
    agent: str | None = None,
    inbox_script: Path | str | None = None,
    since: str | None = None,
    config: AgentInboxWatchConfig | None = None,
    runner=None,
) -> dict:
    """Run the read-only client once; never modifies the mailbox.

    ``runner`` is an injectable subprocess seam for tests; the default runs
    the installed signed launcher script.
    """
    config = config or load_agent_inbox_watch_config()
    agent = agent or config.agent
    if not agent:
        raise ValueError("agent or SCITEX_NOTIFICATION_AGENT_INBOX_AGENT is required")
    configured = inbox_script or config.inbox_script
    if not configured:
        raise ValueError(
            "no inbox client configured: set notification.agent_inbox_watch.inbox_script "
            "or pass --inbox-script"
        )
    client = Path(configured)
    if not client.is_file():
        raise FileNotFoundError(f"inbox client not installed: {client}")
    command = [str(client), "--agent", str(agent)]
    window = since or config.since
    if window:
        command += ["--since", window]
    run = runner or (lambda argv: subprocess.run(argv, capture_output=True, text=True, check=False))
    result = run(command)
    output = "\n".join(part for part in (result.stdout, result.stderr) if part.strip())
    trusted, other = _classify(output)
    return {
        "success": result.returncode == 0,
        "agent": str(agent),
        "trusted_replies": trusted,
        "other_status": other,
        "raw": output.strip(),
    }


def agent_inbox_cron_line(
    *,
    agent: str,
    minutes: int | None = None,
    command: str = "scitex-notification email check-inbox",
) -> str:
    """Return a crontab line for a read-only watch (no file is modified).

    ``minutes`` left out: ``agent_inbox_watch.minutes`` of the config, else 5.
    """
    if minutes is None:
        minutes = load_agent_inbox_watch_config().minutes
    if not 1 <= minutes <= 59:
        raise ValueError("minutes must be between 1 and 59 for a cron minute step")
    return f"*/{minutes} * * * * {command} --agent {shlex.quote(agent)}"


# EOF
