---
name: scitex-notification
description: |
  [WHAT] One-call alerting across 9 backends — audio TTS (spoken notification), desktop popup, emacs minibuffer, matplotlib banner, playwright browser toast, email (SMTP), webhook (HTTP POST), Telegram message, and Twilio phone call / SMS — with automatic fallback (default order: audio → emacs → matplotlib → playwright → email) and level-based routing (info / warning / error / critical can trigger…
  [WHEN] Use whenever the user asks to "notify me when this finishes", "alert me if training fails", "send me an email when done", "call my phone if the server goes down", "text me the result", "push a Telegram message", "beep when the job completes", "escalate to phone call on critical errors", "ping Slack / webhook", or is wiring up notifications from scripts, pipelines, or AI agents.
  [HOW] See sub-skills index for entry points.
tags: [scitex-notification]
allowed-tools: mcp__scitex__notification_*
primary_interface: cli
interfaces:
  python: 0
  cli: 0
  mcp: 0
  skills: 0
  http: 0
---

# scitex-notification

Multi-backend alerting with automatic fallback. One `alert()` covers local and remote delivery.

## Sub-skills

### Mandatory leaves
* [01_installation](01_installation.md) — pip install + extras + smoke verify
* [02_quick-start](02_quick-start.md) — `alert()` with default fallback + Twilio
* [03_python-api](03_python-api.md) — top-level Python surface
* [04_cli-reference](04_cli-reference.md) — `scitex-notification` subcommand summary

### Reference
* [05_backends](05_backends.md) — per-backend setup, env vars, availability checks
* [06_python-api](06_python-api.md) — `alert()`, `call()`, `sms()` signatures, backends table (legacy detail)
* [07_mcp-tools](07_mcp-tools.md) — MCP tool schemas
* [08_configuration](08_configuration.md) — YAML config, `UIConfig`, level-based routing
* [09_email-templates-profiles](09_email-templates-profiles.md) — `notice` template + validation, env-configured email profiles, repeat suppression, `send_email(from_name=)`
* [10_calendar-milestones](10_calendar-milestones.md) — Free/Private Google Calendar milestones: `calendar add-milestone`, duplicate checks, OAuth setup
* [11_agent-update-sender](11_agent-update-sender.md) — operator notices from the Python API, `send-agent-update` CLI, and `notification_send_agent_update` MCP tool
* [12_agent-inbox-watch](12_agent-inbox-watch.md) — read-only operator-reply checks, cron lines, trust rules and private local config
* [13_email-attachments](13_email-attachments.md) — inline images, attached PDFs; type/size/count/name checks; `--attach`
* [14_imap-archive](14_imap-archive.md) — opt-in move of read mail to `\Trash`; IMAP guard, dry run, 0600 log
* [15_reply-threading](15_reply-threading.md) — In-Reply-To / References on `send_email`, `reply_subject`, notice reply subjects (`reply=True`)
* [16_inbound-images](16_inbound-images.md) — every image in received mail: attachments, inline/cid, octet-stream, HEIC→PNG, remote https
* [17_email-drafts](17_email-drafts.md) — place drafts in a mailbox's `\Drafts` folder (one guarded IMAP APPEND, `\Draft` flag); never sends; `drafts` CLI
* [18_notice-file-links](18_notice-file-links.md) — file/folder links: `scitex-open:`/`file:` scheme
* [19_notice-sub-items](19_notice-sub-items.md) — sub-items, code
* [21_notice-filing](21_notice-filing.md) — notices to subfolders
* [22_inbox-routing](22_inbox-routing.md) — one owner per untagged mail
* [23_email-drafts-trash-set-cc](23_email-drafts-trash-set-cc.md) — move drafts to Trash (never expunged) and set the Cc of an existing draft, also one scheduled with Send Later; dry run unless `--yes`

### Environment
* [20_env-vars](20_env-vars.md) — `SCITEX_NOTIFICATION_*` env vars

## Quick Start

```python
import scitex_notification as stxn

# Simple alert — fallback: audio -> emacs -> matplotlib -> playwright -> email
stxn.alert("Training complete!")

# Specific backend, no fallback
stxn.alert("Error in pipeline", backend="email", level="error")

# Multiple backends simultaneously
stxn.alert("Critical!", backend=["audio", "email"])

# Phone call via Twilio (requires SCITEX_NOTIFICATION_TWILIO_* env vars)
stxn.call("Wake up! Server is down!")

# SMS via Twilio
stxn.sms("Build finished successfully")
```

## CLI

```bash
scitex-notification send "Task done!"
scitex-notification send "Error in pipeline" --backend email --level error
scitex-notification send-agent-update --title "paper gates green" \
    --done "101 tests passed" --event-id paper:gates:20261130
scitex-notification call "Wake up!" --repeat 2
scitex-notification send-sms "Build complete"
scitex-notification list-backends     # List available backends
scitex-notification show-config       # Show configuration
scitex-notification mcp start         # Start MCP stdio server
scitex-notification skills list       # Bundled agent-facing skills
scitex-notification docs list         # Package documentation
```

`send-notification`, `config`, `backends`, `print-shell-completion` and
`mcp show-installation` are not commands of this CLI. The canonical names are
`send`, `show-config`, `list-backends`, `print-shell-completion`,
`install-shell-completion` and `mcp install`.

## MCP Tools

| Tool | Purpose |
|------|---------|
| `notify` | Send alert via one or more backends with fallback |
| `notify_by_level` | Route by info / warning / error / critical to configured backend sets |
| `list_notification_backends` | List every registered backend with status |
| `available_notification_backends` | List backends that are currently working (deps + creds OK) |
| `get_notification_config` | Show active config (fallback order, level routing, timeouts) |
| `notification_render_message` | Render structured data with a message template (validated, not sent) |
| `notification_validate_message` | Validate a subject/body against a template; returns violations |
| `notification_send_agent_update` | Compose and send an operator notice (dry-run by default) |
| `notification_skills_list` / `notification_skills_get` | List and read bundled agent-facing skills |

> Note: `call()` (Twilio phone) and `sms()` (Twilio SMS) are exposed via the Python API and CLI, not as standalone MCP tools. They reach through `notify` when `backend="twilio"`.
