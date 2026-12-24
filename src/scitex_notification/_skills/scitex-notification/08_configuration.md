---
description: |
  [TOPIC] Configuration
  [DETAILS] scitex-notification configuration — YAML config file, UIConfig singleton, environment variables, and level-based backend routing.
tags: [scitex-notification-configuration]
---

# Configuration

## Priority Resolution

Configuration is resolved in this order (later overrides earlier):

1. Built-in defaults (hardcoded in `DEFAULT_CONFIG`)
2. One YAML file: `$SCITEX_NOTIFICATION_CONFIG`, else
   `~/.scitex/notification/config.yaml` (under `$SCITEX_DIR` if set)
3. Environment variable overrides (`SCITEX_NOTIFICATION_*`)
4. Direct arguments, such as `alert(..., timeout=10)`

What each caller uses:

| Caller | Reads |
|---|---|
| `alert()`, `send` | `SCITEX_NOTIFICATION_DEFAULT_BACKEND` (the variable, not the YAML key) for the first backend, then the fixed order audio, emacs, matplotlib, playwright, email; `timeouts` |
| MCP `notify` | `default_backend`, `timeouts` |
| MCP `notify_by_level` | `level_backends`, `timeouts` |
| `show-config`, MCP `get_notification_config` | only show the values |

`backend_priority` is shown but changes no delivery. `level` in `alert()` does not
pick a backend.

## YAML Config File

`~/.scitex/notification/config.yaml`, or `SCITEX_NOTIFICATION_CONFIG=/path/to/config.yaml`.

```yaml
notification:
  default_backend: audio
  backend_priority:
    - audio
    - emacs
    - desktop
    - matplotlib
    - playwright
    - email
    - webhook
  level_backends:
    info:     [audio]
    warning:  [audio, emacs]
    error:    [audio, emacs, desktop, email]
    critical: [audio, emacs, desktop, matplotlib, email]
  timeouts:
    matplotlib: 5.0
    playwright: 5.0
```

Both `notification:` and `ui:` are accepted as top-level keys (backward compat).

## Environment Variables

The canonical prefix is `SCITEX_NOTIFICATION_*`.

| Variable | Purpose | Default |
|----------|---------|---------|
| `SCITEX_NOTIFICATION_CONFIG` | Path to YAML config file | — |
| `SCITEX_NOTIFICATION_ENV_SRC` | Path to `.env`/`.src` file or directory to auto-load at import | — |
| `SCITEX_NOTIFICATION_DEFAULT_BACKEND` | Backend tried first when none is given | `audio` |
| `SCITEX_NOTIFICATION_BACKEND_PRIORITY` | Shown only; does not change the fallback order | `audio,emacs,desktop,...` |
| `SCITEX_NOTIFICATION_INFO_BACKENDS` | `notify_by_level` backends for `info` | `audio` |
| `SCITEX_NOTIFICATION_WARNING_BACKENDS` | Same, for `warning` | `audio,emacs` |
| `SCITEX_NOTIFICATION_ERROR_BACKENDS` | Same, for `error` | `audio,emacs,desktop,email` |
| `SCITEX_NOTIFICATION_CRITICAL_BACKENDS` | Same, for `critical` | `audio,emacs,desktop,matplotlib,email` |
| `SCITEX_NOTIFICATION_PHONE_CALL_N_REPEAT` | Default phone call repeat count | `1` |
| `SCITEX_NOTIFICATION_TIMEOUT_MATPLOTLIB` | Popup timeout (seconds) | `5.0` |
| `SCITEX_NOTIFICATION_TIMEOUT_PLAYWRIGHT` | Browser popup timeout (seconds) | `5.0` |

## Env File Auto-Loading

Set `SCITEX_NOTIFICATION_ENV_SRC` to a `.env`/`.src` file or a directory containing `*.src` files. Variables are loaded at `import scitex_notification` time before any backend is used.

```bash
export SCITEX_NOTIFICATION_ENV_SRC=~/.config/scitex/notification.src
```

File format (bash-compatible):
```bash
export SCITEX_NOTIFICATION_TWILIO_SID=ACxxxxxxxxxxxxxxxx
export SCITEX_NOTIFICATION_TWILIO_TOKEN=your_token
SCITEX_NOTIFICATION_EMAIL_FROM=agent@example.com
SCITEX_NOTIFICATION_EMAIL_PASSWORD="app_password_here"
```

The file wins: its variables **replace** the ones already set in the environment,
for example an `export` in your shell or `env` in `.mcp.json`.

## UIConfig Singleton

```python
from scitex_notification._backends._config import get_config, UIConfig

cfg = get_config()                      # returns cached singleton
cfg = get_config("/path/to/config.yaml") # creates new instance with custom path

cfg.default_backend                     # str: "audio"
cfg.backend_priority                    # list[str]: ["audio", "emacs", ...]
cfg.get_available_backend_priority()    # filters by package availability
cfg.get_first_available_backend()       # str: first in priority that is available
cfg.get_backends_for_level(NotifyLevel.ERROR)           # list[str]
cfg.get_available_backends_for_level(NotifyLevel.ERROR) # filtered list
cfg.get_timeout("matplotlib")           # float: 5.0
cfg.reload()                            # re-reads files and env vars
UIConfig.reset()                        # clears singleton (useful for tests)
```

## Default Config (Built-in)

```python
DEFAULT_CONFIG = {
    "default_backend": "audio",
    "backend_priority": [
        "audio", "emacs", "desktop",
        "matplotlib", "playwright", "email", "webhook",
    ],
    "level_backends": {
        "info":     ["audio"],
        "warning":  ["audio", "emacs"],
        "error":    ["audio", "emacs", "desktop", "email"],
        "critical": ["audio", "emacs", "desktop", "matplotlib", "email"],
    },
    "timeouts": {
        "matplotlib": 5.0,
        "playwright": 5.0,
    },
}
```

## is_backend_available()

```python
from scitex_notification._backends._config import is_backend_available

is_backend_available("matplotlib")  # True if matplotlib is importable
is_backend_available("playwright")  # True if playwright is importable
is_backend_available("audio")       # True (no required package)
is_backend_available("email")       # True (uses stdlib smtplib)
```

Note: `is_backend_available()` only checks Python package presence. `backend.is_available()` additionally checks runtime conditions (env vars, services running).
