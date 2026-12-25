---
description: |
  [TOPIC] Backends
  [DETAILS] Per-backend setup requirements, environment variables, and availability conditions for all nine notification backends in scitex-notification.
tags: [scitex-notification-backends]
---

# Backends

## Backend Registry

All backends live in `scitex_notification._backends`. Backend names used in `alert(backend=...)`:

| Backend | Class | Transport | Internet | Notes |
|---------|-------|-----------|----------|-------|
| `audio` | `AudioBackend` | TTS speakers | No | Requires `scitex-audio` package |
| `emacs` | `EmacsBackend` | `emacsclient` | No | Requires Emacs server running |
| `desktop` | `DesktopBackend` | `notify-send` / PowerShell | No | Linux/WSL desktop notifications |
| `matplotlib` | `MatplotlibBackend` | Visual popup window | No | Requires `matplotlib` |
| `playwright` | `PlaywrightBackend` | Browser popup | No | Requires `playwright` |
| `email` | `EmailBackend` | SMTP (smtplib) | Yes | Gmail or custom SMTP |
| `webhook` | `WebhookBackend` | HTTP POST | Yes | Slack, Discord, custom URL |
| `telegram` | `TelegramBackend` | Telegram Bot API | Yes | No SDK dependency (urllib only) |
| `twilio` | `TwilioBackend` | Twilio REST API | Yes | Phone calls only (SMS: `sms()`); no SDK dependency |

Fallback chain (auto-selected when `backend=None`): `audio -> emacs -> matplotlib -> playwright -> email`

Desktop, webhook, telegram and twilio are **explicit-only** — not in the fallback chain.

## audio

Requires `scitex-audio` package (`pip install scitex-audio`).

```python
from scitex_notification._backends._audio import AudioBackend

b = AudioBackend(backend="gtts", speed=1.5, rate=180)
# backend: TTS engine ("gtts", "espeak", ...)
# speed: playback speed multiplier
# rate: words-per-minute for espeak
```

`is_available()`: returns `True` if `scitex_audio` is importable and at least one TTS backend works.

## desktop

Uses `notify-send` on Linux, a native Windows toast through `powershell.exe` on WSL.

No packages required. `is_available()` checks for `notify-send`, or WSL with `powershell.exe`.

## emacs

Shows a popup buffer through `emacsclient --eval`. No Python packages required.

`is_available()`: checks only that `emacsclient` is on PATH; without a running
Emacs server the send then fails.

## matplotlib

```python
from scitex_notification._backends._matplotlib import MatplotlibBackend
```

Requires `matplotlib`. Shows a blocking window that auto-closes after `timeout` seconds:
`alert(..., timeout=10)`, else `SCITEX_NOTIFICATION_TIMEOUT_MATPLOTLIB`, else
`timeouts.matplotlib` in the YAML file (default: `5.0`).

## playwright

```python
from scitex_notification._backends._playwright import PlaywrightBackend
```

Requires `playwright` (`pip install playwright && playwright install chromium`). Shows a browser popup.

Seconds: as above, with `SCITEX_NOTIFICATION_TIMEOUT_PLAYWRIGHT` and `timeouts.playwright`.

## email

Uses `smtplib` from Python stdlib — no extra packages.

Environment variables (checked in order, first non-empty wins):

| Variable | Purpose |
|----------|---------|
| `SCITEX_NOTIFICATION_EMAIL_FROM` | Sender address, also the SMTP login |
| `SCITEX_NOTIFICATION_EMAIL_TO` | Recipient address |
| `SCITEX_NOTIFICATION_EMAIL_PASSWORD` | SMTP password |
| `SCITEX_NOTIFICATION_EMAIL_SMTP_HOST` | SMTP host (default: `smtp.gmail.com`) |
| `SCITEX_NOTIFICATION_EMAIL_SMTP_PORT` | SMTP port (default: `587`) |

Additional fallbacks for cross-package sharing: `SCITEX_SCHOLAR_EMAIL_*`, `SCITEX_EMAIL_*`.

`is_available()`: `True` if FROM and PASSWORD are set. A send also needs TO.

```python
from scitex_notification._backends._email import EmailBackend

b = EmailBackend(recipient="user@example.com", sender="agent@example.com")
```

Images inline and PDFs attached: see [13_email-attachments.md](13_email-attachments.md).

## webhook

Uses `urllib.request` — no extra packages.

```python
from scitex_notification._backends._webhook import WebhookBackend

b = WebhookBackend(url="https://hooks.slack.com/services/...")
```

Or via env: `SCITEX_NOTIFICATION_WEBHOOK_URL`.

Payload format supports both Slack (`text`) and Discord (`content`) simultaneously.

`is_available()`: returns `True` if URL is set.

## telegram

No SDK dependency — uses `urllib.request` only.

| Variable | Purpose |
|----------|---------|
| `SCITEX_NOTIFICATION_TELEGRAM_TOKEN` | Bot token from `@BotFather` |
| `SCITEX_NOTIFICATION_TELEGRAM_CHAT_ID` | Target chat ID |

Supports rich messages via `**kwargs`:

```python
stxn.alert(
    "Analysis done",
    backend="telegram",
    image_path="/tmp/plot.png",        # attach image
    # voice_path="/tmp/audio.ogg",     # attach voice note
    # document_path="/tmp/report.pdf", # attach document
)
```

Text messages are truncated at 4096 chars (Telegram limit).

Successful sends return a neutral delivery receipt. For Telegram,
`delivery_id` is the Bot API `message_id`. A caller-supplied
`idempotency_key` is preserved for end-to-end correlation; the receipt reports
`idempotency_enforced: false` because Telegram does not provide native send
deduplication.

The canonical CLI surface uses the same backend:

```bash
scitex-notification send "Agent finished" --backend telegram
```

This backend is outbound notification delivery. Bidirectional agent ingress,
acknowledgement, queueing, and steering belong to the agent communication
gateway rather than the notification backend.

`is_available()`: returns `True` if both `bot_token` and `chat_id` are set.

## twilio

No SDK dependency — uses `urllib.request` with Basic Auth.

| Variable | Purpose |
|----------|---------|
| `SCITEX_NOTIFICATION_TWILIO_SID` | Twilio Account SID |
| `SCITEX_NOTIFICATION_TWILIO_TOKEN` | Twilio Auth Token |
| `SCITEX_NOTIFICATION_TWILIO_FROM` | Twilio phone number (e.g., `+15550001111`) |
| `SCITEX_NOTIFICATION_TWILIO_TO` | Destination phone number |
| `SCITEX_NOTIFICATION_TWILIO_FLOW` | Studio Flow SID (optional, e.g., `FWxxx`) |

`is_available()`: returns `True` only if all four required vars are set.

- `repeat` kwarg: call N times, 30s apart. Default from `$SCITEX_NOTIFICATION_PHONE_CALL_N_REPEAT` (default: `1`). Set to `1` if iOS Emergency Bypass is configured; `2` triggers iOS "Repeated Calls" bypass (2+ calls within 3 min).
- `flow_sid` kwarg: triggers Twilio Studio Flow instead of direct TwiML
- TwiML uses voice `"alice"`, language `"en-US"`, repeats message twice with 2s pause

```python
from scitex_notification._backends._twilio import TwilioBackend, send_sms

# Direct SMS (not via alert())
import asyncio
result = asyncio.run(send_sms("Hello", to_number="+81900000000"))
print(result.success, result.details)
```

## BaseNotifyBackend

Every backend subclasses `BaseNotifyBackend` and implements two members:
`async send(message, title=None, level=NotifyLevel.INFO, **kwargs) -> NotifyResult`
and `is_available() -> bool`. `name` supplies the registry key.

## NotifyResult / NotifyLevel

`NotifyResult(success: bool, backend: str, message: str, timestamp: str — ISO 8601,
error: str | None = None, details: dict | None = None)`.
`NotifyLevel` = `INFO | WARNING | ERROR | CRITICAL`.
