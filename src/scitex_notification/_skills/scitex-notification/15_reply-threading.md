---
description: |
  [TOPIC] Reply Threading
  [DETAILS] Send a message into an existing mail conversation: In-Reply-To / References via send_email, reply_subject for "Re:", and notice validation of reply subjects.
tags: [scitex-notification-reply-threading]
---

# Reply threading

Mail clients group messages into one conversation when a message names its
parent in `In-Reply-To`, lists the chain in `References`, and keeps the
parent's subject behind one `Re: `. Recurring notices sent without these
each start a new thread, which is hard to follow on a phone.

## Python API

```python
import scitex_notification as stxn

parent_id = "<17000.abc@scitex.ai>"            # Message-ID of the parent
chain = stxn.thread_references(parent_id, parent_references)
stxn.send_email(
    to, stxn.reply_subject(parent_subject), body,
    message_id=new_id, in_reply_to=parent_id, references=chain, ...
)
```

- `reply_subject("RE: 返信: [SciTeX-a] DONE: x")` -> `"Re: [SciTeX-a] DONE: x"`
  (the original subject is kept as is, old `[SciTeX][a]` threads included).
- `thread_references(parent, parent_refs)` -> the parent's chain followed by
  the parent, deduplicated; longer than 20 keeps the root and the newest.
- `reply_headers(in_reply_to, references)` -> checked header values; any
  value that is not `<local@domain>` raises `ValueError` before SMTP.

## Notice replies

A notice sent into a thread keeps the thread's subject. Validate it with
`reply=True`:

```python
stxn.validate_message("notice", "Re: [SciTeX-a] DONE: x", body, agent="a", reply=True)
```

Threads started before 2026-12-21 carry the old subject form
`[SciTeX][<agent>]`; `Re: [SciTeX][a] DONE: x` still validates, so replies
to them keep their thread. New notices are rendered only as `[SciTeX-<agent>]`.

Exactly one `Re: ` followed by a valid notice subject is accepted. The
subject's KIND then belongs to the thread's first notice, so the
KIND-vs-NEEDS YOU consistency rules are skipped; the body's own sections
(`■ NEEDS YOU` first) say whether the reader must act. Validate the notice
with its own subject first, then the reply subject.

The operator notification client exposes this as
`send.sh --in-reply-to <event-id|imap-uid>` and `--thread-key <key>`.
