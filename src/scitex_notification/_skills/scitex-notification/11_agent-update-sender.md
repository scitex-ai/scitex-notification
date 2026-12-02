---
description: |
  [TOPIC] Agent Update Sender
  [DETAILS] Send a formatted operator notice from the Python API, the CLI, or the MCP tool; dry-run first, stable event ids, deployment-owned routing.
tags: [scitex-notification-agent-update-sender]
---

# Agent update sender

Use `scitex-notification send-agent-update --smtp-profile operator` to send
with the package's SMTP backend. Define the named profile in the service's
environment using the Notification profile interface. The profile owns the
sender, recipient, and credential source. The native route uses a seven-day
host-local dedupe window per route and event ID and returns a Message-ID.

Deploy the backend under a scoped identity when agents should only request
actions. Existing deployments can use `send_script` to delegate to their
external launcher. Keep deployment-specific routes in private configuration.

## Local configuration

Defaults live in local files, not in code. Resolution order (highest first):

1. `--config PATH` (or `config_path=` in Python)
2. `SCITEX_NOTIFICATION_CONFIG` / individual `SCITEX_NOTIFICATION_AGENT_UPDATE_*` env vars
3. `<project>/.scitex/notification/config.yaml`
4. `~/.scitex/notification/config.yaml` (or `$SCITEX_DIR/notification/config.yaml`)

```yaml
notification:
  agent_update:
    agent: review-agent
    host: worker-01          # optional; hostname is the default
    refs: [review-agent] # optional
    smtp_profile: operator      # alternatively configure send_script
    event_prefix: review-agent
    dry_run: true             # safe default; override per call
```

Secrets never go in this file. A template is at
`examples/agent-update-config.yaml`.

## Python API

```python
import scitex_notification as stxn

data = stxn.build_agent_notice(
    title="two decisions",
    agent="review-agent",
    questions=[{"text": "Push the PR?", "options": ["yes", "wait"], "recommend": "yes"}],
    done=["101 tests passed"],
    refs=["e316b21"],
)
result = stxn.deliver_agent_notice(data, event_id="review:decisions:20261130", dry_run=True)
# result: success, status, subject, recipients, receipt, notice_file
```

`dry_run=True` validates the notice and reports the resolved envelope without
contacting SMTP. Set it False only for a genuinely new notice with a stable
`event_id`.

## CLI

```bash
scitex-notification send-agent-update --title "paper gates green" \
    --agent review-agent --done "101 tests passed" \
    --event-id review:gates:20261130 --dry-run

scitex-notification send-agent-update --title "two decisions" \
    --question '{"text":"PR?","options":["yes","wait"],"recommend":"yes"}' \
    --event-id review:decisions:20261130
```

Options: `--title` (required), `--event-id` (required), `--agent` (default
`SCITEX_CARDS_AGENT_ID`), `--kind`, `--question` (repeatable JSON), `--done`,
`--running`, `--host`, `--ref`, `--smtp-profile`, `--send-script`, `--out`, `--dry-run`.

## MCP tool

`notification_send_agent_update` takes `title`, optional `questions`, `done`,
`running`, `agent`, `host`, `refs`, `kind`, `event_id` and `dry_run`. It
defaults to `dry_run=true`; a real send needs `dry_run=false` and an explicit
`event_id`. The result envelope matches the Python API.

## Rules

- At least one section (question, done or running bullet) is required by the
  notice template.
- Never send from the watchdog; it is read-only. Only the agent's own notice
  goes out through this sender.
- An SMTP acceptance is not proof of inbox delivery; the operator's reply is
  the confirmation.
