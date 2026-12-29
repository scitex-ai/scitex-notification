---
description: |
  [TOPIC] Email Drafts: move to Trash, set Cc
  [DETAILS] `drafts trash` moves named drafts of the Drafts folder or its Send Later subfolder to the Trash folder (UID MOVE, never expunged from Trash). `drafts set-cc` sets the Cc header of an existing draft by a raw header splice, re-append, check, then moving the original to Trash; X-Send-Later-* headers are never added or changed. Dry run unless --yes. What is not verified.
tags: [scitex-notification-drafts-trash-set-cc]
---

# Email drafts: move to Trash, set Cc

The mailbox owner asked (2026-12-06) that agents can move and remove drafts.
His standing rule for mail tools: everything except sending and hard
deletion; Trash is allowed. Both verbs act only on the Drafts folder and its
Send Later subfolder (see [17_email-drafts](17_email-drafts.md) for the
folders, the guard and the CLI environment). Both are a dry run unless
`apply=True` / `--yes`.

- **Trash (0.9.16).** `trash_drafts(client, mailbox, uids)` /
  `drafts trash` moves named drafts to the Trash folder. Source: the
  Drafts folder or its Send Later subfolder, by the names `list` prints,
  nothing else. Destination: the one folder the server marks `\Trash`
  (else one unique well-known name); two candidates are refused. It is a
  move, never a deletion: `UID MOVE`, or without MOVE `UID COPY` + `UID
  STORE +FLAGS.SILENT (\Deleted)` + `UID EXPUNGE` of those UIDs (UIDPLUS);
  a server with neither is refused, because a plain EXPUNGE would remove
  other `\Deleted` mail for good. Nothing in Trash is flagged or expunged.
  A dry run unless `apply=True` / `--yes`; it shows uid, From, To, Cc,
  Subject and the Send Later time. Before the move the folder is opened
  with SELECT and each message is read again: a changed UIDVALIDITY,
  Message-ID or header refuses the whole run. `--uidvalidity N` pins the
  value a dry run printed. Afterwards both folders are examined; each
  message reports `absent_from_source`, `trash_uids` (the new UIDs in Trash
  with its Message-ID) and `verified`. A draft without a Message-ID (phone
  mail apps save such drafts) is found among the new UIDs in Trash by the
  SHA-256 of its header and its size. A draft naming a protected address
  (From, Sender, Reply-To, To, Cc, Bcc) refuses the whole run and is not
  described. At most 50 UIDs per run.
- **Set Cc (0.9.16).** `set_draft_cc(client, mailbox, uid, cc)` /
  `drafts set-cc` sets (adds or replaces) the Cc header of one draft,
  also one scheduled with Send Later. IMAP cannot edit a stored message,
  so the draft is replaced by a copy. `splice_cc` cuts the raw header into
  its fields, removes the Cc fields and puts one new, folded Cc field
  where the first stood (else after To); the message is not parsed and
  written again. It refuses to return unless the blank line and body are
  the same bytes, every other header field is the same bytes in the same
  order, and the `X-Send-Later-*` fields are the same bytes. The copy is
  appended to the same folder with the same flags and internal date, read
  back, and checked (Cc addresses, `X-Send-Later-*` fields, body SHA-256,
  flags); then the original is moved to Trash as above. If a check fails
  nothing is removed: `replaced` is false, `error` names both UIDs, exit 1.
  Cc is validated like `put --cc`. Refused before any write: an invalid or
  protected Cc address, a draft naming a protected address, bare CR or LF
  line ends (the bytes could not be stored again unchanged), a `\Deleted`
  draft, a server that could not move the original to Trash afterwards,
  and a draft Send Later sends within 10 minutes or whose send time cannot
  be read (for a moment both copies exist; one about to be sent could go
  out twice).
- **No scheduling.** `set-cc` has no option that names a time and never
  adds, changes or removes an `X-Send-Later-*` header, so it cannot
  schedule or reschedule anything; a draft without `X-Send-Later-At`
  cannot gain one (tested, also with header-injection text in `--cc`).
  Sending stays with the mailbox owner.
- **Not verified.** Whether the Send Later add-on on the owner's laptop
  picks up the re-appended copy and sends it at the scheduled time. The
  add-on reads the `X-Send-Later-*` headers and the copy keeps them byte
  for byte, with the same Message-ID, but the copy has a new UID, and this
  was tested against a loopback IMAP server only. It can be confirmed
  only on his machine: after a `set-cc --yes`, the message should still
  show in Thunderbird's Send Later column with its time and the new Cc.
  A draft open in a compose window at that moment is not covered either:
  saving it would write the old text back as a new draft.
