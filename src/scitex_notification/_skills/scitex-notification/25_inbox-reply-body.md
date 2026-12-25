---
description: |
  [TOPIC] Reply Body of Received Mail
  [DETAILS] Extract the new text of an operator reply (plain text or HTML converted; answers between quoted lines are kept). Never shortened by default; an optional cut is a config knob and is always announced with the original length.
tags: [scitex-notification-inbox-reply-body]
---

# Reply body of received mail

An agent reading the operator's reply needs his new text, whole. The package
owns that logic so no skill script keeps its own copy:

```python
import email, email.policy
from scitex_notification._inbound import extract_reply_body

message = email.message_from_bytes(raw, policy=email.policy.default)
body = extract_reply_body(message, mailbox="agent@example.org")
```

What it does, in order:

1. `plain_text(message)`: the `text/plain` part, or `text/html` converted
   (scripts and styles dropped). Attachments are never read.
2. `strip_quoted(text, mailbox)`: control and bidi characters removed, then
   every line he wrote, above, between and below the quotes. Of the quoted lines
   (`>`, or `<blockquote>` in HTML) only the one directly above each answer
   stays, shortened to 100 characters, so one sees what he answers. Lines such
   as `On ... wrote:` or `2026年12月21日 ... のメール:` and the signature below
   `-- ` are left out. Old text without `>` (below an Outlook `From:`/`Sent:`
   block, `-----Original Message-----`, a forwarded mail) cannot be told from
   his: it is dropped, and the last line says
   `[text below the quoted head was not shown (N lines)]`.
3. `limit_body(body, max_body_chars)`: nothing, unless a limit is configured.

## No cut by default; the limit is a config knob

```yaml
# ~/.scitex/notification/config.yaml (or <project>/.scitex/notification/config.yaml)
notification:
  inbox:
    max_body_chars: null   # default: never cut
```

Set an integer only if a reader really needs it. A cut body ends with a notice
that names the key and the original length, never silently:

```
[... truncated: showing the first 4000 of 9873 characters (notification.inbox.max_body_chars = 4000)]
```

The usual precedence applies (`notice-filing.yaml` < user `config.yaml` <
project `config.yaml` < `$SCITEX_NOTIFICATION_CONFIG` < explicit `config_path`).
There is no environment-variable override for this knob. A value other than
`null` or a positive integer raises `ValueError`.

`load_inbox_config()` returns the resolved `InboxConfig`; pass
`config=InboxConfig(max_body_chars=...)` to `extract_reply_body` to override it
in code.
