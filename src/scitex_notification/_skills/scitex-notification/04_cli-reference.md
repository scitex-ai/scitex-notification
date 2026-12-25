---
description: |
  [TOPIC] Cli Reference
  [DETAILS] scitex-notification CLI commands — send, send-agent-update, send-email, call, send-sms, list-backends, show-config, mcp, skills, docs, and telegram-channel subcommands with all options.
tags: [scitex-notification-cli-reference]
---

# CLI Reference

Entry point: `scitex-notification` (defined in `pyproject.toml` as `scitex_notification._cli:main`).

```
scitex-notification [OPTIONS] COMMAND [ARGS]...
```

Global options:
- `--help-recursive` — print help for all subcommands
- `--json` — output as structured JSON

## send

Send a notification via configured backends.

```bash
scitex-notification send MESSAGE [OPTIONS]
```

| Option | Short | Default | Description |
|--------|-------|---------|-------------|
| `--title TEXT` | `-t` | — | Notification title |
| `--backend CHOICE` | `-b` | fallback chain | One of: `audio`, `emacs`, `matplotlib`, `playwright`, `email`, `telegram`, `twilio`, `desktop`, `webhook`. An explicit backend is used ONLY there and fails loud (no silent swap); add `--fallback` to opt into fallback. |
| `--level CHOICE` | `-l` | `info` | `info` \| `warning` \| `error` \| `critical` |
| `--no-fallback` | — | off | Pin a bare send to the single default backend |
| `--fallback` | — | off | Let an explicit `--backend` fall back on failure |
| `--dry-run` | — | off | Print what would be sent without sending |
| `-y`, `--yes` | — | off | Suppress interactive confirmation |
| `--json` | — | off | Output as structured JSON |

```bash
scitex-notification send "Task complete!"
scitex-notification send "Error in step 3" --backend email --level error
scitex-notification send "Hello" --title "CI Alert" --no-fallback --json
scitex-notification send "Test" --dry-run
```

## send-agent-update

Compose the `notice` template and deliver it to the operator through the fixed
operator route configured by the deployment. See [11_agent-update-sender](11_agent-update-sender.md).

```bash
scitex-notification send-agent-update --title "paper gates green" \
  --agent paper-scitex-clew --done "101 tests passed" \
  --event-id paper:gates:20261130 --dry-run
```

| Option | Default | Description |
|--------|---------|-------------|
| `--title TEXT` | required | one-line subject |
| `--event-id TEXT` | required | stable dedupe key |
| `--agent TEXT` | `SCITEX_CARDS_AGENT_ID` | agent identity |
| `--kind CHOICE` | inferred | `NEEDS-YOU`, `AWAITING-OPERATOR`, `STOPPED`, `AWAITING-CLIENT`, `DONE`, `FYI` (see 09 for meanings) |
| `--question JSON` | — | repeatable `{text, options, recommend}` |
| `--done LINE` / `--running LINE` | — | repeatable bullets |
| `--host TEXT` / `--ref ID` | hostname / — | footer metadata |
| `--send-script PATH` | config `send_script` | operator client `send.sh`; without either the command fails |
| `--out PATH` | scratch | save notice JSON (0600) |
| `--dry-run` / `--no-dry-run` | local config | validate without SMTP / really send |
| `--config PATH` | resolution chain | config.yaml override |
| `-y`, `--yes` | off | explicit confirmation (no prompt is asked) |

## call

Make a phone call via Twilio. Requires `SCITEX_NOTIFICATION_TWILIO_*` env vars.

```bash
scitex-notification call MESSAGE [OPTIONS]
```

| Option | Short | Default | Description |
|--------|-------|---------|-------------|
| `--title TEXT` | `-t` | — | Call title/context |
| `--level CHOICE` | `-l` | `info` | Alert level |
| `--to TEXT` | — | env var | Destination phone number (overrides `SCITEX_NOTIFICATION_TWILIO_TO`) |
| `--repeat INT` | `-r` | `$SCITEX_NOTIFICATION_PHONE_CALL_N_REPEAT` (default: `1`) | Repeat call N times (30s apart). Use `1` with iOS Emergency Bypass; `2` for iOS "Repeated Calls" bypass. |
| `--flow-sid TEXT` | — | — | Twilio Studio Flow SID |
| `--dry-run` | — | off | Print what would happen without calling |
| `--json` | — | off | Output as structured JSON |


Required env vars:
```bash
export SCITEX_NOTIFICATION_TWILIO_SID=ACxxxxxxxxxxxxxxxx
export SCITEX_NOTIFICATION_TWILIO_TOKEN=your_auth_token
export SCITEX_NOTIFICATION_TWILIO_FROM=+15550001111
export SCITEX_NOTIFICATION_TWILIO_TO=+81900000000
```

## send-sms

Send an SMS via Twilio. Requires `SCITEX_NOTIFICATION_TWILIO_*` env vars.

```bash
scitex-notification send-sms MESSAGE [OPTIONS]
```

| Option | Short | Default | Description |
|--------|-------|---------|-------------|
| `--title TEXT` | `-t` | — | SMS title (prepended to message) |
| `--to TEXT` | — | env var | Destination phone number |
| `--dry-run` | — | off | Print what would happen without sending |
| `--json` | — | off | Output as structured JSON |

```bash
scitex-notification send-sms "Build finished!"
scitex-notification send-sms "Alert!" --to +61400000000
scitex-notification send-sms "Test" --title "CI" --dry-run
```

## list-backends

List all notification backends and their availability.

```bash
scitex-notification list-backends [--json]
```

Output shows fallback-order backends with `available`/`not available` status, plus the explicit-only ones (`desktop`, `webhook`, `telegram`, `twilio`), which are never tried on their own.

## show-config

Show current notification configuration.

```bash
scitex-notification show-config [--json]
```

Displays: default backend, `backend_priority`, first available backend. `send` does not
use this priority; see [08_configuration](08_configuration.md).

## mcp

MCP (Model Context Protocol) server management subgroup.

```bash
scitex-notification mcp start              # Start the MCP stdio server
scitex-notification mcp doctor             # Check MCP server health and dependencies
scitex-notification mcp list-tools         # List available MCP tools
scitex-notification mcp install           # Show MCP server installation instructions
```

## email

Read-only agent-inbox operations: `email check-inbox` and `email show-cron`.
See [12_agent-inbox-watch](12_agent-inbox-watch.md) for commands, config and rules.

## client-mail

Read one client's mails about one case, read-only: `client-mail list CASE`,
`client-mail read CASE NUMBER`, `client-mail save-attachments CASE NUMBER`, each
with `--agent NAME`. See [26_client-mail](26_client-mail.md).

## telegram-channel

Telegram channel for Claude Code. By default it only sends; to receive messages too,
set the polling variable:

```bash
export SCITEX_NOTIFICATION_TELEGRAM_POLLING_ENABLED=true
scitex-notification telegram-channel start
```

Starts the Telegram channel MCP server (`scitex_notification.telegram_channel`).

## list-python-apis

List public Python APIs of the package.

## docs

View package documentation (via `scitex_dev`, if installed).

```bash
scitex-notification docs list
scitex-notification docs get [PAGE_NAME]
```


## Templates, profiles, profile sends

`list-templates`, `render-message DATA_FILE`, `validate-message -s SUBJECT -f BODY [--agent A]`,
`show-profile NAME`, `send-email -p PROFILE ...` — see
[09_email-templates-profiles](09_email-templates-profiles.md).
