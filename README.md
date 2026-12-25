<!-- ---
!-- Timestamp: 2026-03-16 09:11:05
!-- Author: ywatanabe
!-- File: /home/ywatanabe/proj/scitex-notification/README.md
!-- --- -->

# SciTeX Notification (<code>scitex-notification</code>)

<p align="center">
  <a href="https://scitex.ai">
    <img src="docs/scitex-icon-navy-inverted.png" alt="SciTeX" width="80">
  </a>
</p>

<p align="center"><b>One-call alerting across 9 backends — audio, desktop, emacs, matplotlib, playwright, email, webhook, Telegram, Twilio.</b></p>

<p align="center">
  <a href="https://scitex-notification.readthedocs.io/">Full Documentation</a> · <code>uv pip install scitex-notification[all]</code>
</p>

<!-- scitex-badges:start -->
<p align="center">
  <a href="https://pypi.org/project/scitex-notification/"><img src="https://img.shields.io/pypi/v/scitex-notification?label=pypi" alt="pypi"></a>
  <a href="https://pypi.org/project/scitex-notification/"><img src="https://img.shields.io/pypi/pyversions/scitex-notification?label=python" alt="python"></a>
  <a href="https://scitex-notification.readthedocs.io/en/latest/"><img src="https://img.shields.io/github/actions/workflow/status/ywatanabe1989/scitex-notification/ci.yml?branch=develop&label=docs" alt="docs"></a>
  <a href="https://scitex-notification.readthedocs.io/en/latest/"><img src="https://img.shields.io/readthedocs/scitex-notification?label=docs" alt="docs"></a>
</p>
<p align="center">
  <a href="https://github.com/ywatanabe1989/scitex-notification/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ywatanabe1989/scitex-notification/ci.yml?branch=develop&label=tests" alt="tests"></a>
  <a href="https://github.com/ywatanabe1989/scitex-notification/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ywatanabe1989/scitex-notification/ci.yml?branch=develop&label=install-check" alt="install-check"></a>
  <a href="https://github.com/ywatanabe1989/scitex-notification/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/ywatanabe1989/scitex-notification/ci.yml?branch=develop&label=quality" alt="quality"></a>
  <a href="https://codecov.io/gh/ywatanabe1989/scitex-notification"><img src="https://img.shields.io/codecov/c/github/ywatanabe1989/scitex-notification/develop?label=cov" alt="cov"></a>
</p>
<!-- scitex-badges:end -->

---

## Problem and Solution

| # | Problem | Solution |
|---|---------|----------|
| 1 | **Ad-hoc alerting zoo** — `smtplib.sendmail`, `requests.post(slack_webhook, …)`, `plyer.notify`, `twilio.rest.Client`, `print + beep` all demand different APIs, env vars, and error handling | **One call, nine backends** — `stxn.alert("done")` routes across audio TTS, desktop, emacs, matplotlib, playwright, email, webhook, Telegram, and Twilio with a unified signature |
| 2 | **Silent failures waste hours** — a webhook 500s or SMTP is down and the agent never tells you, so you stare at the terminal "just in case" | **Automatic fallback chain** — default order audio → emacs → matplotlib → playwright → email; it stops at the first backend that succeeds; the MCP tool `notify_by_level` uses the backends you configured per level |
| 3 | **AI agents have no voice** — long-running jobs and overnight training finish unnoticed; you can't leave your desk or sleep through a run | **Escalation to phone/SMS** — call `stxn.call()` / `stxn.sms()` (Twilio) yourself for critical events; audio TTS covers the room, Telegram / webhook covers everyone else |

## Supported Backends

<details>
<summary>9 backends with unified API</summary>

| Backend | API | Transport | Cost | Internet | Notes |
|---------|-----|-----------|------|----------|-------|
| Audio | `alert()` | TTS to local speakers | Free | No | Via [scitex-audio](https://github.com/ywatanabe1989/scitex-audio); SSH relay supported |
| Desktop | `alert()` | `notify-send` / PowerShell | Free | No | Linux / WSL |
| Emacs | `alert()` | `emacsclient` message | Free | No | Popup, minibuffer, or alert |
| Matplotlib | `alert()` | Visual popup window | Free | No | |
| Playwright | `alert()` | Browser popup | Free | No | |
| Email | `alert()` | SMTP | Free | Required | Gmail, SMTP relay |
| Webhook | `alert()` | HTTP POST | Free | Required | Slack, Discord, custom endpoints |
| Telegram | `alert()` | Telegram Bot API | Free | Required | |
| Twilio | `call()` `sms()` | Phone call / SMS | Paid | Required | [Twilio](https://www.twilio.com/) setup needed |

`alert()` tries backends in fallback order until one succeeds. `call()` and `sms()` target Twilio directly.

</details>

## Auditory Feedback -> Phone Call Escalation

When an AI agent needs your attention — even while you sleep — it can escalate from audio to phone call.

<p align="center">
  <img src="docs/called-take-your-time.png" alt="Agent escalation workflow in terminal" width="420">
</p>

<sub><b>Figure 1.</b> Claude Code terminal showing audio → phone call escalation after 7 consecutive auditory feedbacks with no response from the user.</sub>

<p align="center">
  <img src="docs/scitex-alert.png" alt="SciTeX Alert — phone call history" height="280">
</p>

<sub><b>Figure 2.</b> iPhone receiving repeated "SciTeX Alert" calls from the AI agent.</sub>

> **Penetrating iPhone Silent Mode**:
> 1. **Emergency Bypass (most reliable)**: Save your Twilio number as a contact → Ringtone → enable **Emergency Bypass**. All calls ring regardless of Focus/Silent mode.
> 2. **Repeated Calls (fallback)**: iOS allows the second call from the same number within 3 minutes to ring through. `repeat=2` triggers this automatically with a 30-second gap.

<details>
<summary><strong>Example Command for Claude Code (`/speak-and-continue`)</strong></summary>

The [`/speak-and-continue` command](./docs/speak-and-continue.md) is a real-world example of scitex-notification in action. It configures an AI coding agent (Claude Code) to:

1. **Provide TTS feedback** via `audio_speak` MCP tool while working autonomously
2. **Repeat** the same audio message when the user sends `/speak-and-continue` again (they may be away)
3. **Count** consecutive speaks without user response (spoke counter)
4. **Escalate to phone call** after 7 unanswered speaks — waking the user if asleep

This enables a 24/7 development workflow: the agent works autonomously, speaks progress aloud, and calls your phone when it needs your attention or when all tasks are complete.

</details>

## Quickstart

```python
import scitex_notification as stxn

stxn.alert("Training complete!")                    # fallback chain
stxn.alert("Critical error", level="critical")      # same channels; level never phones
stxn.call("Server is down — wake up!")              # Twilio phone
stxn.sms("Build finished")                          # Twilio SMS
```

## Demo

```python
import scitex_notification as stxn

stxn.alert("training complete")               # default fallback chain
stxn.alert("OOM!", level="critical")          # same chain, marked critical
stxn.call("server is down — wake up!")        # Twilio voice
```

<p align="center">
  <img src="docs/called-take-your-time.png" alt="Audio → phone-call escalation" width="380">
</p>

<sub><b>Figure 3.</b> Audio → phone-call escalation demo: a spoken alert followed by a Twilio voice call.</sub>

## Installation

```bash
uv pip install "scitex-notification[all]"
```

Requires Python >= 3.10.

<details>
<summary>Per-backend extras</summary>

```bash
uv pip install "scitex-notification[audio]"    # audio alerts via scitex-audio
uv pip install "scitex-notification[twilio]"   # Twilio SDK (calls and SMS work without it)
uv pip install "scitex-notification[mcp]"      # MCP server for AI agents
uv pip install "scitex-notification[all]"      # everything
```

</details>

## Architecture

```mermaid
flowchart LR
    A["stxn.alert(msg)"] --> B{"fallback chain"}
    B --> C["audio TTS"]
    C --> E["emacs"]
    E --> F["matplotlib"]
    F --> G["playwright"]
    G --> H["email"]
    A -- "backend=..." --> D["desktop / webhook / Telegram / Twilio call"]
    S["stxn.call() / stxn.sms()"] --> I["Twilio call / SMS"]
    J["AI agent"] --> K["MCP notify"]
    K -- "given or default backend, no fallback" --> L["any backend"]
```

<sub><b>Figure 4.</b> Alert routing: the fallback chain tries each available backend in order. The other backends, phone and SMS are used only when asked for. The MCP tool <code>notify</code> has no fallback.</sub>

## 4 Interfaces

<details open>
<summary><strong>Python API</strong></summary>

<br>

```python
import scitex_notification as notification

notification.alert("Job done")                           # default backend (with fallback)
notification.alert("Error", backend="email")             # specific backend
notification.alert("Critical", backend=["email", "audio"]) # in order, until one succeeds
notification.call("Urgent!")                             # phone call via Twilio
notification.sms("Build done!")                          # SMS via Twilio
notification.available_backends()                        # list usable backends
```

> **[Full API reference](https://scitex-notification.readthedocs.io/en/latest/api/scitex_notification.html)**

</details>

<details>
<summary><strong>CLI Commands</strong></summary>

<br>

```bash
scitex-notification --help                       # Show all commands
scitex-notification send "Job done"              # Send via default backend
scitex-notification send "Done" --backend email  # Send via specific backend
scitex-notification send-agent-update --title "update" --done "tests green" \
    --event-id agent:update:1                    # Operator notice (dry-run by config)
scitex-notification email check-inbox --agent review-agent  # Read-only replies
scitex-notification client-mail list case-1 --agent agent-1  # Read-only: one client, one case
scitex-notification show-config                  # Show configuration
scitex-notification list-backends                # List available backends
scitex-notification mcp list-tools              # List MCP tools
```

> **[Full CLI reference](https://scitex-notification.readthedocs.io/en/latest/quickstart.html)**

Agent status notices to the operator use the reusable
[`send_agent_update.py`](docs/agent-update-sender.md) helper, which composes
the notice template and delegates to the fixed operator client.

</details>

<details>
<summary><strong>MCP Server — for AI Agents</strong></summary>

<br>

AI agents can send notifications and check system status autonomously.

| Tool | Description |
|------|-------------|
| `notify` | Send on the given backend(s) or the default one; no fallback |
| `notify_by_level` | Send on the backends configured for the level |
| `list_notification_backends` | List all backends with availability status |
| `get_notification_config` | Show current notification configuration |

```bash
scitex-notification mcp start
```

> **[Full MCP specification](https://scitex-notification.readthedocs.io/en/latest/api/scitex_notification._mcp.html)**

</details>

## Setup

Environmental Variables List [`.env.example`](.env.example).

### MCP Server

For AI Agents such as Claude Code.

<details>
<summary><strong>Example</strong></summary>

Add `.mcp.json` to your project root. Use `SCITEX_NOTIFICATION_ENV_SRC` to load all configuration from a `.src` file — this keeps `.mcp.json` static across environments:

```json
{
  "mcpServers": {
    "scitex-notification": {
      "command": "scitex-notification",
      "args": ["mcp", "start"],
      "env": {
        "SCITEX_NOTIFICATION_DEFAULT_BACKEND": "audio",
        "SCITEX_NOTIFICATION_TWILIO_SID": "ACxxxxxxx",
        "SCITEX_NOTIFICATION_TWILIO_TOKEN": "...",
        "SCITEX_NOTIFICATION_TWILIO_FROM": "+XX-XXX-XXX-XXXX",
        "SCITEX_NOTIFICATION_TWILIO_TO": "+XX-XXX-XXX-XXXX",
        "SCITEX_AUDIO_RELAY_PORT": "${SCITEX_AUDIO_RELAY_PORT}"
      }
    }
  }
}
```

</details>

### Speakers Centralization

Remote machines can speak from your local speakers.

Setup example can be seen at [`./docs/audio-relay-setup.src`](./docs/audio-relay-setup.src)

<details>
<summary><strong>Example</strong></summary>

<br>

**1. Local machine** (has speakers) — start the relay server:

```bash
scitex-audio relay start --port 31293
```

**2. SSH config** (`~/.ssh/config`) — forward the relay port:

```
Host my-server
    HostName 192.168.x.x
    RemoteForward 31293 127.0.0.1:31293
```

**3. Remote server** — audio plays on your local speakers:

```python
import scitex_notification as notify
notify.alert("Training complete. Val loss: 0.042")
```

**4. Shell profile** (optional) — auto-configure per host:

```bash
# ~/.bashrc.d/audio.src (sourced via SCITEX_AUDIO_ENV_SRC)
export SCITEX_AUDIO_RELAY_PORT=31293

# Local machine: run relay server
if [[ "$(hostname)" == "my-laptop" ]]; then
    export SCITEX_AUDIO_MODE=local
    scitex-audio relay start --port $SCITEX_AUDIO_RELAY_PORT &>/dev/null &
fi

# Remote server: use relay via SSH tunnel
if [[ "$(hostname)" == "my-server" ]]; then
    export SCITEX_AUDIO_MODE=remote
fi
```

</details>

### Twilio for Phone Call and SMS

<details>
<summary><strong>Example</strong></summary>

```bash
export SCITEX_NOTIFICATION_DEFAULT_BACKEND=audio
export SCITEX_NOTIFICATION_TWILIO_SID=ACxxxxxxx
export SCITEX_NOTIFICATION_TWILIO_TOKEN=...
export SCITEX_NOTIFICATION_TWILIO_FROM=+XX-XXX-XXX-XXXX
export SCITEX_NOTIFICATION_TWILIO_TO=+XX-XXX-XXX-XXXX
```

</details>

### Google Calendar Milestones

Record milestones (release published, PR merged, result verified) as
zero-duration, Free, Private calendar entries (0.4.0+):

```bash
export SCITEX_NOTIFICATION_GCAL_ACCOUNT=<account>
scitex-notification calendar authorize          # one-time owner consent
scitex-notification calendar add-milestone -c "<Calendar>" -t "<title>" \
    --at 2026-01-01T09:00:00+09:00 -n "<note>" --dry-run
```

One-time Google Cloud and host setup, SSH tunnels for a remote host, the
Testing-mode 7-day token expiry and troubleshooting:
[Google Calendar Channel Setup](./docs/sphinx/calendar_setup.rst)
([online](https://scitex-notification.readthedocs.io/en/latest/calendar_setup.html)).

## Part of SciTeX

`scitex-notification` is part of [**SciTeX**](https://scitex.ai). Install via
the umbrella with `pip install scitex[notification]` to use as
`scitex.notification` (Python) or `scitex notification ...` (CLI).

The SciTeX system follows the Four Freedoms for Scientific Research below, inspired by [the Free Software Definition](https://www.gnu.org/philosophy/free-sw.en.html):

>Four Freedoms for Scientific Research
>
>0. The freedom to **run** your research anywhere — your machine, your terms.
>1. The freedom to **study** how every step works — from raw data to final manuscript.
>2. The freedom to **redistribute** your workflows, not just your papers.
>3. The freedom to **modify** any module and share improvements with the community.
>
>AGPL-3.0 — because we believe research infrastructure deserves the same freedoms as the software it runs on.

---

<p align="center">
  <a href="https://scitex.ai" target="_blank"><img src="docs/scitex-icon-navy-inverted.png" alt="SciTeX" width="40"/></a>
</p>

<!-- EOF -->