---
description: |
  [TOPIC] Notice filing (move delivered notices into subfolders)
  [DETAILS] After a notice is sent by SMTP, move it in the recipient's mailbox from INBOX into the subfolder a YAML knob names for its agent or subject. UID MOVE only, into existing subfolders of one pinned parent folder; `notices show-config|list-folders|move` CLI; a notice that cannot be filed stays in INBOX.
tags: [scitex-notification-notice-filing]
---

# Notice filing (move only)

Agents email one person from a shared sender address. He keeps a folder per
project under one parent folder and wants each notice in its folder. The
notice is sent as before (SMTP, a new message); afterwards it is moved in
*his* mailbox from INBOX into its subfolder. Delivery never depends on
filing: a notice that cannot be filed stays in INBOX.

## The knob

`~/.scitex/notification/notice-filing.yaml` (shared across hosts), overridden
key by key by `~/.scitex/notification/config.yaml` (host-private), then
`$SCITEX_NOTIFICATION_CONFIG`. Project scope is not read: one run files every
agent's notices. Scalars resolve as direct argument -> YAML -> environment
(`SCITEX_NOTIFICATION_NOTICE_FILING_<KEY>`) -> default.

```yaml
notification:
  notice_filing:
    enabled: true              # default false: nothing moves
    new_mail_only: true        # default true: a sending wrapper drops reply/thread options
    default_folder: scitex ecosystem   # "" (default) = unmatched notices stay in INBOX
    backlog_days: 1            # only notices that arrived this recently (0 = no limit)
    max_messages: 50           # per run (1-500)
    rules:                     # first match wins, before `agents`
      - {subject: '(?i)sensor|signal', folder: sensor-data}
      - {agent: 'atlas', subject: 'security', folder: scitex ecosystem}
    agents:                    # agent name (glob) -> folder
      atlas: atlas
      "affairs*": affairs
```

- A folder is a path relative to the parent, `/` between components, matched
  to the server's folders ignoring case. `""`, `INBOX` or `none` = leave in
  INBOX. Absolute paths, `..`, wildcards and control characters are refused,
  and so is the whole knob when any entry is unusable.
- The agent is read from the From display name `SciTeX Agent (<agent>)`.
- `rules[].agent` is a glob, `rules[].subject` a regular expression searched
  in the subject; a rule with both needs both.
- A rule on the agent tag should match both subject forms, the new
  `[SciTeX-atlas]` and the older `[SciTeX][atlas]`: `'^(?:Re: )?\[SciTeX(?:-|\]\[)atlas\]'`.

```bash
scitex-notification notices show-config --json
scitex-notification notices show-config --agent atlas --subject '[SciTeX-atlas] DONE: x'
```

## Filing

Identity and bounds come from the environment only, so a launcher pins them:
`SCITEX_NOTIFICATION_FILING_{USER,PASSWORD,IMAP_HOST,IMAP_PORT,PARENT,SENDER,LOG}`
(`IMAP_TLS=0` only for a loopback host). `notices rescue` also needs
`SCITEX_NOTIFICATION_FILING_JUNK` (the exact junk folder name, one per line) and
`SCITEX_NOTIFICATION_FILING_AUTHSERV` (below); without them it exits 2. There is
no option to name a destination.

```bash
scitex-notification notices list-folders          # parent and its subfolders (LIST only)
scitex-notification notices list-folders --all-names   # every folder name, raw and decoded (one LIST; to pin the parent)
scitex-notification notices move --dry-run        # plan only (EXAMINE); also the default
scitex-notification notices move --yes            # UID MOVE
scitex-notification notices move --yes --message-id '<id@host>' --wait 60
scitex-notification notices restore                # dry run: count per subfolder
scitex-notification notices restore --yes          # UID MOVE everything filed back to INBOX
scitex-notification notices rescue [--all] [--why]  # dry run: our notices in the junk folder
scitex-notification notices rescue --yes           # UID MOVE our own notices from junk to INBOX
```

```python
import scitex_notification as stxn

config = stxn.load_filing_config()
client = stxn.connect_drafts_imap(host, 993, owner, password)   # guarded, TLS verified
plan = stxn.file_notices(client, config, parent="Agents inbox",
                         sender="agent@example.org", owner=owner,
                         apply=True, log_path=log)
print(plan.moved, plan.skipped, plan.error)
client.logout()
```

A message moves only when all of these hold:

- its single From address is exactly `SENDER`, and To/Cc names `USER`;
- no From, Sender, Reply-To, To, Cc or Bcc names a protected address
  (`keeper@scitex.ai`, a package constant);
- it is not `\Deleted` and arrived within `backlog_days`;
- the knob names a folder for it, and that folder exists under the parent,
  is selectable and has no special-use attribute (`\Trash`, `\Junk`, ...).

The parent is the one folder whose last path component equals `PARENT`
(ignoring case, spaces, `-`, `_`), at the top level or under INBOX. Zero or
several matches are refused, without naming any other folder.

Guarantees, enforced by the guarded IMAP client before a command reaches the
wire (`approve_move`): the only write is `UID MOVE` of the planned UIDs into
the approved subfolder. COPY, STORE, EXPUNGE, APPEND, CREATE, DELETE, RENAME
and CLOSE are refused; no folder is created; a server without MOVE is
refused. Only header fields are fetched (`BODY.PEEK`), so no flag changes and
no body is read. A moved message keeps its bytes, Message-ID and flags
(unread stays unread), so replies still thread to it. A failed MOVE leaves
the notice in INBOX and is reported (`error`, exit 1); nothing is retried,
deleted or duplicated. Running it again moves nothing more.

**The sender is not authenticated.** Eligibility is decided from the From
header alone; SPF, DKIM and DMARC results are not consulted. A stranger who
forges `From: "SciTeX Agent (atlas)" <SENDER>` to the owner can therefore get
that mail filed into the `atlas` subfolder instead of INBOX. That is the whole
effect: the mail is moved once, to an existing subfolder of the parent, never
read beyond its address and subject headers, never deleted, answered or
forwarded, and the receiving server's own spam and DMARC handling has already
run. Read a notice's authenticity from its headers, not from its folder.

**`rescue` does authenticate (0.9.17).** It moves a notice from the pinned
junk folder to INBOX only when the topmost Authentication-Results header
carries exactly the pinned authserv-id (`SCITEX_NOTIFICATION_FILING_AUTHSERV`;
no pin, no run), holds no `fail` anywhere, and has either an aligned
`dkim=pass` / `dmarc=pass`, or `auth=pass` with `smtp.auth` equal to
`SENDER` while the topmost Received is that server's own authenticated hop
(`with ESMTPA` / `ESMTPSA`). The second way is only as strong as `SENDER`'s
password. Anything else with our From is listed as unauthenticated and
stays. `--why` shows the authserv-id and the Received `by` / `with`.

Each move is logged (UID, UIDVALIDITY, agent, folder, SHA-256 of the
Message-ID; no address or subject) to a 0600 file, default
`~/.scitex/notification/runtime/notice-filing/filing-log.jsonl`.
