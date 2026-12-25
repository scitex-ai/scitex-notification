---
description: |
  [TOPIC] scitex-notification Quick Start
  [DETAILS] Smallest useful example — `alert()` with default fallback, plus phone call and SMS via Twilio.
tags: [scitex-notification-quick-start]
---

# Quick Start

## One-call alert

```python
import scitex_notification as stxn

stxn.alert("Training complete!")
```

Default fallback order: `audio → emacs → matplotlib → playwright → email`.
It stops at the first backend that succeeds. If all fail it returns `False`
and logs the reasons as a warning; it raises nothing, so check the result.

## Specific backend, no fallback

```python
stxn.alert("Pipeline error", backend="email", level="error")
```

Raises `ValueError` if email is not configured, `RuntimeError` if the send fails.

## Several channels

```python
for backend in ("audio", "email"):
    stxn.alert("Critical!", backend=backend)
```

One call with `backend=["audio", "email"]` is a fallback order: when audio
plays, no email is sent.

## Phone call / SMS via Twilio

```python
stxn.call("Wake up! Server is down!")
stxn.sms("Build finished successfully")
```

Requires the `SCITEX_NOTIFICATION_TWILIO_*` env vars; no extra package.

## CLI

```bash
scitex-notification send "Task done!"
scitex-notification call "Wake up!" --repeat 2
scitex-notification send-sms "Build complete"
scitex-notification list-backends
scitex-notification show-config
```

## Next steps

- `03_python-api.md` — full Python surface
- `04_cli-reference.md` — full CLI surface
- `05_backends.md` — per-backend setup, env vars, availability checks
- `08_configuration.md` — YAML config and level-based routing
- `20_env-vars.md` — environment variables
