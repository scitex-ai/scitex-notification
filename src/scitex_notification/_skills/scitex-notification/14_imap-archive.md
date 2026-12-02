---
description: |
  [TOPIC] IMAP Archive of Processed Mail
  [DETAILS] Opt-in move of reported, read messages into the server's Trash (SPECIAL-USE \Trash), with a read-only IMAP command guard, MOVE or UIDPLUS, dry run by default and a 0600 log.
tags: [scitex-notification-imap-archive]
---

# IMAP archive of processed mail

A reply inbox that an agent reads (EXAMINE + `BODY.PEEK`, a local UID cursor)
keeps growing. `archive_processed` moves the messages that are already
handled into the folder the server marks `\Trash`, so the mailbox owner can
still restore them. It never deletes permanently.

## Python API

```python
import scitex_notification as stxn

client = stxn.GuardedIMAP4_SSL(host, 993)       # read-only until approved
client.login(user, password)
plan = stxn.archive_processed(
    client,
    cursor_uid=812,             # highest UID the reader has reported
    uidvalidity="1700000000",   # the cursor's UIDVALIDITY
    before_date=cutoff,         # and/or before_uid=...
    include=lambda header: ..., # e.g. "an operator reply to this mailbox"
    apply=False,                # dry run (default): EXAMINE, nothing changes
    log_path=log,               # needed for apply=True
)
print("\n".join(stxn.describe_plan(plan)))
client.logout()                 # never CLOSE: it expunges
```

A message is eligible only when its UID is at or below `cursor_uid`, it is
before the explicit bound, `include(header)` accepts it, it is read
(`\Seen`; pass `require_seen=False` when the reader's cursor is the record of what was read, as with a BODY.PEEK reader), and it is not already `\Deleted`. `plan.skipped` names every
other message under its first failing reason (`unreported`, `unread`,
`not-before-bound`, `not-a-reported-kind`, `already-deleted`).

## Safety properties

- **Guard.** `GuardedIMAP4_SSL` (and `GuardedIMAP4` for loopback/STARTTLS)
  passes every command through `check_imap_command`. Read-only by default:
  STORE, COPY, MOVE, EXPUNGE, APPEND, SELECT, CLOSE and fetches that set
  `\Seen` (`BODY[`, `RFC822`) are refused before they reach the wire. An
  applied archive opens a write session in which only `UID MOVE`, `UID COPY`,
  `UID STORE +FLAGS.SILENT (\Deleted)` and `UID EXPUNGE` are allowed, only
  for the approved UIDs, only into the discovered Trash; it is revoked when
  the call returns.
- **Trash discovery.** The single folder with the RFC 6154 `\Trash`
  attribute; otherwise a single well-known name (`Trash`, `Deleted Items`,
  `Deleted Messages`, `INBOX.Trash`, `削除済みアイテム`, `ゴミ箱`; names are
  decoded from modified UTF-7). None or several: refused.
- **Move.** `UID MOVE` (RFC 6851) when offered; otherwise `UID COPY`, then
  `\Deleted`, then `UID EXPUNGE` of exactly those UIDs (RFC 4315 UIDPLUS). A
  server with neither is refused: a plain EXPUNGE could remove other
  `\Deleted` mail.
- **Cursor check.** A server UIDVALIDITY different from the cursor's is
  refused, because the cursor no longer names the same messages.
- **Log.** One JSON line per UID before (`moving`) and after (`moved` /
  `not-moved`) the move: time, mailbox, UIDVALIDITY, UID, SHA-256 of the
  Message-ID, Trash name, method. No address or subject. The file is 0600 in
  a 0700 directory; symlinks are refused.

The operator notification client exposes this as
`inbox --archive-processed --before <uid|date> [--apply]`, with the cursor
taken as the lowest inbox cursor of the host.
