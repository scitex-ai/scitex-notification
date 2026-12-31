#!/usr/bin/env python3
"""CLI: which agent answers an unthreaded operator mail (no mailbox access).

The caller reads the mail with its own approved inbox tool and passes the
subject, the body and one identifier here. Nothing is fetched or sent.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import click


def _emit(payload: dict) -> None:
    click.echo(json.dumps(payload, ensure_ascii=False, indent=2))


def _fail(message: str, code: int = 2) -> None:
    _emit({"success": False, "error": message})
    sys.exit(code)


def _config():
    from .._inbox_routing import RoutingConfigError, load_routing_config

    try:
        return load_routing_config()
    except RoutingConfigError as exc:
        _fail(f"inbox_routing config: {exc}")


def _key(message_id, mailbox, uid) -> str:
    from .._inbox_routing import ClaimRefused, mail_key

    try:
        return mail_key(message_id, mailbox, uid)
    except ClaimRefused as exc:
        _fail(str(exc))


def _body(body_file) -> str:
    if not body_file:
        return ""
    try:
        return Path(body_file).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        _fail(f"cannot read --body-file: {type(exc).__name__}")


_MAIL = [
    click.option("--message-id", default=None, help="the mail's Message-ID"),
    click.option("--mailbox", default="agent@scitex.ai", show_default=True),
    click.option(
        "--uid", type=int, default=None, help="IMAP UID, without a Message-ID"
    ),
]


def _mail_options(function):
    for option in reversed(_MAIL):
        function = option(function)
    return function


@click.group("inbox")
def inbox_group():
    """Decide which agent answers an unthreaded operator mail."""


@inbox_group.command("show-config")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON (always)")
def show_config_cmd(as_json):
    """Print the resolved routing knob.

    \b
    Example:
      scitex-notification inbox show-config
    """
    _emit({"success": True, **_config().as_dict()})


@inbox_group.command("route")
@click.option("--subject", default="", help="the mail's subject")
@click.option("--body-file", default=None, help="UTF-8 file with the mail's text")
def route_cmd(subject, body_file):
    """Name the agent for one mail; nothing is written.

    \b
    Example:
      scitex-notification inbox route --subject 'ACME の件' --body-file body.txt
    """
    from .._inbox_routing import route_mail

    config = _config()
    _emit({"success": True, **route_mail(subject, _body(body_file), config).as_dict()})


@inbox_group.command("claim")
@click.option("--agent", required=True, help="the agent asking (you)")
@click.option("--subject", default="", help="the mail's subject")
@click.option("--body-file", default=None, help="UTF-8 file with the mail's text")
@click.option("--received", default=None, help="when the mail arrived (ISO 8601)")
@click.option("--dry-run", is_flag=True, help="say what would happen; write nothing")
@_mail_options
def claim_cmd(agent, subject, body_file, received, dry_run, message_id, mailbox, uid):
    """Answer, dispatch or skip one mail; the owner is recorded once.

    \b
    action "answer":   it is yours; answer it in a new notice naming yourself.
    action "dispatch": you are the dispatcher and no rule placed it; answer
                       it, or hand it on with `inbox assign`.
    action "skip":     another agent owns it or will; do nothing.

    \b
    Examples:
      scitex-notification inbox claim --agent office --uid 600 --subject 'ACME の件'
      scitex-notification inbox claim --agent office --uid 600 --dry-run
    """
    from .._inbox_routing import ClaimRefused, ClaimStore, decide, route_mail

    config = _config()
    if not config.enabled:
        _fail("inbox routing is disabled (notification.inbox_routing.enabled)")
    key = _key(message_id, mailbox, uid)
    try:
        arrived = dt.datetime.fromisoformat(received) if received else None
    except ValueError:
        _fail("--received must be ISO 8601, e.g. 2026-12-06T12:00:00+09:00")
    if arrived is not None and arrived.tzinfo is None:
        arrived = arrived.replace(tzinfo=dt.timezone.utc)
    route = route_mail(subject, _body(body_file), config)
    agent = config.known_name(agent) or agent
    try:
        decision = decide(
            key,
            route,
            agent,
            config,
            ClaimStore(config.claims_dir),
            received=arrived,
            apply=not dry_run,
        )
    except ClaimRefused as exc:
        _fail(str(exc))
    _emit(
        {
            "success": True,
            "applied": not dry_run,
            **decision.as_dict(),
            "route": route.as_dict(),
        }
    )


@inbox_group.command("assign")
@click.option("--to", "to", required=True, help="the agent that will answer")
@click.option("--by", "by", required=True, help="the current owner (you)")
@_mail_options
def assign_cmd(to, by, message_id, mailbox, uid):
    """Hand a mail you own to another agent (dispatcher choice, or a redirect).

    \b
    Example:
      scitex-notification inbox assign --uid 600 --by affairs --to office
    """
    from .._inbox_routing import ClaimRefused, ClaimStore

    config = _config()
    owner = config.known_name(to)
    if owner is None:
        _fail(
            f"{to!r} is not an agent of the routing knob; it has: "
            + ", ".join(config.names)
        )
    try:
        claim = ClaimStore(config.claims_dir).assign(
            _key(message_id, mailbox, uid), owner, config.known_name(by) or by
        )
    except ClaimRefused as exc:
        _fail(str(exc))
    _emit({"success": True, **claim.as_dict()})


@inbox_group.command("show-claim")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON (always)")
@_mail_options
def show_claim_cmd(as_json, message_id, mailbox, uid):
    """Print who owns one mail, or that nobody does yet.

    \b
    Example:
      scitex-notification inbox show-claim --uid 600
    """
    from .._inbox_routing import ClaimStore

    claim = ClaimStore(_config().claims_dir).get(_key(message_id, mailbox, uid))
    _emit(
        {
            "success": True,
            "claimed": claim is not None,
            **(claim.as_dict() if claim else {}),
        }
    )


COMMANDS = (inbox_group,)

# EOF
