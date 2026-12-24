#!/usr/bin/env python3
"""CLI: read-only agent-inbox checks and cron generation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click


def _emit(payload: dict) -> None:
    click.echo(json.dumps(payload, ensure_ascii=False))


@click.group("email")
def email_group():
    """Read-only email operations for agents."""


@email_group.command("check-inbox")
@click.option("--agent", help="agent identity (default: local config / env)")
@click.option("--inbox-script", type=click.Path(), help="signed inbox client")
@click.option("--since", help="window such as 30m, 6h, 1d, 2w or YYYY-MM-DD")
def check_inbox_cmd(agent, inbox_script, since):
    """Check one agent's inbox without changing any message flags.

    \b
    Examples:
      scitex-notification email check-inbox --agent paper-scitex-clew
      scitex-notification email check-inbox --since 1d
    """
    from .._inbox_watch import check_agent_inbox, load_agent_inbox_watch_config

    config = load_agent_inbox_watch_config()
    try:
        result = check_agent_inbox(
            agent=agent or config.agent,
            inbox_script=Path(inbox_script) if inbox_script else None,
            since=since,
            config=config,
        )
    except (ValueError, FileNotFoundError, OSError) as exc:
        click.echo(f"error: {exc}", err=True)
        sys.exit(2)
    _emit(result)
    if not result["success"]:
        sys.exit(1)


@email_group.command("show-cron")
@click.option("--agent", required=True, help="agent identity")
@click.option(
    "--minutes",
    type=int,
    help="cron minute step, 1-59 (default: agent_inbox_watch.minutes, else 5)",
)
@click.option("--json", "as_json", is_flag=True, help="Output as structured JSON")
@click.option(
    "--command",
    default="scitex-notification email check-inbox",
    show_default=True,
    help="base command; --agent is appended",
)
def show_cron_cmd(agent, minutes, command, as_json):
    """Print a crontab line; nothing is installed or modified.

    \b
    Example:
      scitex-notification email show-cron --agent paper-scitex-clew --minutes 5
    """
    from .._inbox_watch import agent_inbox_cron_line, load_agent_inbox_watch_config

    if minutes is None:
        minutes = load_agent_inbox_watch_config().minutes
    try:
        line = agent_inbox_cron_line(agent=agent, minutes=minutes, command=command)
    except ValueError as exc:
        click.echo(f"error: {exc}", err=True)
        sys.exit(2)
    if as_json:
        _emit({"cron_line": line, "agent": agent, "minutes": minutes})
    else:
        click.echo(line)


COMMANDS = [email_group]

# EOF
