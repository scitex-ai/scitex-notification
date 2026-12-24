---
description: |
  [TOPIC] Agent Update Sender
  [DETAILS] Send a formatted operator notice from the Python API, the CLI, or the MCP tool; dry-run first, stable event ids, fixed agent@ recipients.
tags: [scitex-notification-agent-update-sender]
---

# Agent update sender

`scitex_notification` composes the `notice` template from simple fields and
hands delivery to the installed operator client (`send.sh`). The client owns
the fixed sender (`agent@scitex.ai`), recipients (`ywatanabe@scitex.ai` and
`ywata1989@gmail.com`), signed launcher, receipts and dedupe. No credential
is handled by this package.

## Local configuration

Defaults live in local files, not in code. Resolution order (highest first):

1. Options and arguments of the call
2. `SCITEX_NOTIFICATION_AGENT_UPDATE_{AGENT,HOST,SEND_SCRIPT,EVENT_PREFIX,DRY_RUN}`;
   they also win over the file of `--config`
3. `--config PATH` (or `load_agent_update_config(PATH)` in Python)
4. The file named by `SCITEX_NOTIFICATION_CONFIG`
5. `<project>/.scitex/notification/config.yaml`
6. `~/.scitex/notification/config.yaml` (or `$SCITEX_DIR/notification/config.yaml`)

CLI and MCP take the agent from `SCITEX_CARDS_AGENT_ID` before this configuration.

```yaml
notification:
  agent_update:
    agent: paper-scitex-clew
    host: compute-02          # optional; hostname is the default
    refs: [paper-scitex-clew] # optional
    send_script: /path/to/send.sh  # required, full path; no default
    event_prefix: paper-scitex-clew
    dry_run: true             # safe default; override per call
```

Without `send_script` (here, in the variable or as `--send-script`) every call
fails, dry runs too. Secrets never go in this file. A template is at
`examples/agent-update-config.yaml`.

## Python API

```python
import scitex_notification as stxn

data = stxn.build_agent_notice(
    title="two decisions",
    agent="paper-scitex-clew",
    questions=[{"text": "Push the PR?", "options": ["yes", "wait"], "recommend": "yes"}],
    done=["101 tests passed"],
    refs=["e316b21"],
)
result = stxn.deliver_agent_notice(data, event_id="paper:decisions:20261130", dry_run=True)
# result: success, status, subject, recipients, receipt, notice_file
```

`dry_run=True` validates the notice and reports the resolved envelope without
contacting SMTP. Set it False only for a genuinely new notice with a stable
`event_id`.

## CLI

```bash
scitex-notification send-agent-update --title "paper gates green" \
    --agent paper-scitex-clew --done "101 tests passed" \
    --event-id paper:gates:20261130 --dry-run

# really sends
scitex-notification send-agent-update --title "two decisions" --no-dry-run \
    --question '{"text":"PR?","options":["yes","wait"],"recommend":"yes"}' \
    --event-id paper:decisions:20261130
```

Options: `--title` (required), `--event-id` (required), `--agent` (default
`SCITEX_CARDS_AGENT_ID`), `--kind`, `--question` (repeatable JSON), `--done`,
`--running`, `--host`, `--ref`, `--send-script`, `--out`, `--dry-run` /
`--no-dry-run`. With neither, `dry_run` of the configuration decides; its default
is true, so a real send needs `--no-dry-run`.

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
