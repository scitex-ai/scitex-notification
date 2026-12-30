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
   every line he wrote, above, between and below the quotes, his signature
   included. Only what the mail itself marks as old is left out, always with a
   count at the end:
   - quoted lines (`>`, or `<blockquote>` in HTML). The one directly above each
     answer stays, shortened to 100 characters, so one sees what he answers:
     `[N lines marked as quoted; only the one above an answer is shown]`.
   - a forwarded mail, for it may hold a password:
     `[a forwarded mail was not shown (N lines)]`. An answer below it is hidden too.
     A line that only resembles a forward line needs two header lines directly below it;
     without them everything is shown, below the border line. If the forwarded text
     is marked with `>`, only those lines are left out, and none of them is repeated.

   The line that introduces a quote is shown in brackets, not left out:
   `[above the quote: On Mon, 21 Dec 2026 at 10:00, ... wrote:]`. It is normally the
   mail program's; it can also be a sentence of his with a date and an address.

   Old text without `>` (below an Outlook `From:`/`Sent:` block,
   `-----Original Message-----`) cannot be told from his. It is shown whole, below
   `[border uncertain: an old mail may begin here; nothing below was left out]`.
   Read all of it: his answer may stand below the old mail, and old text there is
   not his answer. Without this line there can still be old text, pasted or below a
   single header line. A program may split the body at the first line that starts with
   `[border uncertain:`; a line of the mail itself that looks like one of these
   added lines is shown with `(written in the mail) ` in front.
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
