---
description: |
  [TOPIC] Mcp Tools
  [DETAILS] MCP tool schemas for scitex-notification — notify, notify_by_level, list_notification_backends, available_notification_backends, get_notification_config.
tags: [scitex-notification-mcp-tools]
---

# MCP Tools

`scitex-notification mcp list-tools` shows every tool. Start the server with:

```bash
scitex-notification mcp start
```

## notify

Send a notification via the given backend(s), or the default one. There is no
fallback: when a backend fails nothing else is tried, so read `results`.

**Required**: `message` (string)

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `message` | string | required | Notification message |
| `title` | string | — | Optional title |
| `level` | enum | `"info"` | `info` \| `warning` \| `error` \| `critical` |
| `backend` | string | config default | Single backend name; `twilio` makes a phone call, never an SMS |
| `backends` | array of string | — | Send on every one of these |
| `timeout` | number | config `timeouts` | Seconds a popup stays (`matplotlib`, `playwright`, `emacs`) |

Response:
```json
{
  "success": true,
  "message": "Training done",
  "title": null,
  "level": "info",
  "backends_used": ["audio"],
  "results": [{"backend": "audio", "success": true, "error": null, "details": null}],
  "success_count": 1,
  "total_count": 1,
  "timestamp": "2026-03-25T10:00:00"
}
```

## notify_by_level

Send notification using backends configured for a specific level (`level_backends` from config).

**Required**: `message` (string)

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `message` | string | required | Notification message |
| `title` | string | — | Optional title |
| `level` | enum | `"info"` | Determines which backends are used (from `level_backends` config) |

For `level="critical"` the default config uses: `audio, emacs, desktop, matplotlib, email`.

## notification_send_agent_update

Compose an operator notice and deliver it through the fixed agent email route.

**Required**: `title` (string). **Safe default**: `dry_run=true`.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `title` | string | required | one-line subject |
| `questions` | array of object | — | `{text, options, recommend}` |
| `done` / `running` | array of string | — | notice bullets |
| `agent` | string | `SCITEX_CARDS_AGENT_ID` | agent identity |
| `host` / `refs` | string / array | hostname / — | footer metadata |
| `kind` | enum | inferred | `NEEDS-YOU`, `AWAITING-OPERATOR`, `STOPPED`, `AWAITING-CLIENT`, `DONE`, `FYI` (see 09 for meanings) |
| `event_id` | string | — | required for a real send |
| `dry_run` | boolean | `true` | validate only; never SMTP |

Response: `{success, status, subject, recipients, receipt, notice_file}` (or
`{success: false, error}`). See [11_agent-update-sender](11_agent-update-sender.md).

## list_notification_backends

List all backends with their status. No input required.

Response:
```json
{
  "success": true,
  "backends": [
    {"name": "audio", "available": true, "package_available": true, "class": "AudioBackend"},
    {"name": "email", "available": false, "package_available": true, "class": "EmailBackend"},
    ...
  ],
  "total_count": 9,
  "available_count": 3,
  "timestamp": "2026-03-25T10:00:00"
}
```

## available_notification_backends

Get list of currently working backends only. No input required.

Response:
```json
{
  "success": true,
  "available_backends": ["audio", "emacs"],
  "count": 2,
  "timestamp": "2026-03-25T10:00:00"
}
```

## get_notification_config

Get current configuration including priority, level mappings, and timeouts. No input required.

Response:
```json
{
  "success": true,
  "config": {
    "default_backend": "audio",
    "backend_priority": ["audio", "emacs", "desktop", "matplotlib", "playwright", "email", "webhook"],
    "available_priority": ["audio", "emacs"],
    "first_available": "audio",
    "level_backends": {
      "info": ["audio"],
      "warning": ["audio", "emacs"],
      "error": ["audio", "emacs", "desktop", "email"],
      "critical": ["audio", "emacs", "desktop", "matplotlib", "email"]
    },
    "timeouts": {"matplotlib": 5.0, "playwright": 5.0}
  },
  "timestamp": "2026-03-25T10:00:00"
}
```

## MCP Tool Names (as registered)

`mcp list-tools --json` reports these exact names; use them directly in tool
calls and in `allowed-tools` patterns (`mcp__scitex__notification_*` covers
the notification-prefixed ones):

`notify`, `notify_by_level`, `list_notification_backends`,
`available_notification_backends`, `get_notification_config`,
`notification_skills_list`, `notification_skills_get`,
`notification_render_message`, `notification_send_agent_update`,
`notification_validate_message`, and `document_send`, `document_receive`,
`document_get_status`, `document_list_jobs`, `document_check_fax_number`
([24_documents-pdf-fax](24_documents-pdf-fax.md)).

There is no second prefixing layer (`notification_send` / `notification_call`
/ `notification_backends` / `notification_config` are not registered names).


## Message templates

`notification_render_message(data, template="notice")` and
`notification_validate_message(subject, body, template="notice", agent=None)`
render / validate only; they never send. See
[09_email-templates-profiles](09_email-templates-profiles.md).
