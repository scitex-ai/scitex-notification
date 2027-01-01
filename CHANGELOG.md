# Changelog

All notable changes to `scitex-notification` are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.14.3] - 2027-01-01

### Fixed

- The greeting to the mail server (`EHLO`) names the domain of the sender. It named the
  computer, which the receiver of a mail may then see in its `Received` lines.

## [0.14.2] - 2027-01-01

### Fixed

- Every mail this package sends now has the lines `Date` and `Message-ID`, each once. The
  standard for mail (RFC 5322) requires `Date`, and mail without them is more easily taken
  for junk. `Date` is the present time with its zone; `Message-ID` ends in the domain of the
  sender, never in the name of the computer. A value you give yourself stays.
  How it was before:

  | Way | `Date` | `Message-ID` |
  |---|---|---|
  | `send_email`, `send_with_profile`, `send-email` | missing | only if you gave one |
  | `send-agent-update` with a profile | missing | there |
  | `EmailBackend` (`alert` by mail), `send_gmail`, `notify` | missing | missing |
  | Documents by mail and fax by mail gateway | missing | missing |
  | Drafts (`drafts` commands) | there | there |

- The help pages inside the package have their three small pictures, which 0.14.1 lacked.

## [0.14.1] - 2027-01-01

### Fixed

- `client-mail check-length`: a line of the writer's own with date and time, or ending in
  書きました, no longer hides the text below it from the count. On success it says how much
  it counted: `OK（本文120字、5行）` instead of `OK`. The exit codes are the same.
- The help pages inside the package are those of this version; they were of 0.2.8.
  `scripts/build_help_pages.py` builds them.

## [0.14.0] - 2027-01-01

### Added

- `client-mail check-length` checks a draft file before it is sent: characters and lines of
  the newly written text against limits you give, and no headings or bold marks. Quoted mail
  and the signature do not count.

## [0.13.0] - 2027-01-01

### Added

- `calendar edit-milestone` and `calendar remove-milestone` (`edit_milestone`,
  `remove_milestone`) correct or remove a milestone. `add-milestone` now marks its entries;
  an entry without the mark is refused (`--unmarked` for those of older versions), as is
  one that changed after it was read. Removal needs `--yes`.
- `calendar list-events` rows carry `meeting`, `response` and `event_type`: which rows are
  copies of one meeting, the answer to an invitation, and the kind of entry.
- The times to ring before a meeting (`_calendar/_rings.py`), with quiet hours in
  `notification.meeting_rings`. Nothing rings yet: no command uses it.
- `drafts put` looks at what the recipients already have: Sent, Trash, Drafts and its Send
  Later subfolder, 90 days back, for every To and Cc address. The same mail (it answers
  the same message, has the same subject outside a thread, or a text at least 70 % alike)
  is refused, also when the mailbox owner threw it away. Any other mail found is listed
  with a code and needs `--seen CODE --why-needed SENTENCE`, which is logged. Only
  `--owner-word 'uid N: ...'` places the same mail again. A folder that cannot be read
  refuses the draft.

### Changed

- Calendar commands without `SCITEX_NOTIFICATION_GCAL_ACCOUNT` say which variable is missing,
  what it is for and how to set it.
- `send_email(from_name=, header_from=)`: `Reply-To` carries the display name too, so the
  reply window of a mail app shows who gets the answer. The address stays the mailbox.

### Removed

- The archives on PyPI no longer hold font files, documentation build caches and the output of
  demo runs. `THIRD_PARTY_LICENSES` names the parts of others in the built help pages.

### Fixed

- Words of the writer of a reply were dropped. Below a head without `>` marks (Outlook,
  `Original Message`) the text is now shown whole, below a line that says the border is
  uncertain. The line that introduces a quote is shown in brackets, and signatures are
  shown. Only quoted lines and a forwarded mail with all below it are left out, and the
  last lines count them.
- `drafts trash` moves drafts without a Message-ID, as phone mail apps save them. It
  used to refuse the whole run. Such a draft is found again in Trash among the new UIDs,
  by the SHA-256 of its header and its size; `drafts set-cc` still needs a Message-ID.

## [0.12.0] - 2026-12-25

### Added

- Inbox routing: `name_prefixes: [bot-]` in the settings lets an agent called
  `bot-billing` claim, hand on and receive the mails of the entry `billing`. Without it
  such an agent got `skip` and `assign` refused its name, so a mail looked ownerless.
- Inbox routing: `general_agents: [sales]` names agents whose keywords stand in many
  cases. Such an agent gets a mail only when no other agent matches.
- A line that begins with `<agent> さん` (`さま`, `様`) names that agent, like `<agent>:`.

### Changed

- `inbox assign` to an unknown name lists the names it knows.

## [0.11.0] - 2026-12-25

### Added

- `client-mail list|read|save-attachments`: an agent reads the mails of one client about
  one case, in every folder, and nothing else. A YAML setting file that others cannot
  write says which senders, subject words and dates belong to a case; the caller names
  only the case and a mail's number. Read-only (EXAMINE, BODY.PEEK, IMAP guard).
- The text is shown only when the mailbox's own server confirms the sender (DMARC, or
  DKIM of the sender's domain); a case can allow the others. Paragraphs that may hold a
  password are hidden, and so is a text that cannot be decoded for certain. Each read is
  logged before and after, attachments are saved privately and never opened. Skill leaf
  `26_client-mail.md`.
- `client-mail list` says how many mails of a listed sender were left out because another
  number follows the case number, with date and UID only.
- `count_server_results()`: counts over the headers of mails you already have whether
  your mail server writes its own Authentication-Results on every mail from outside, and
  whether above or below its entry `Received`. Numbers only.
- `client-mail` needs that place (`SCITEX_NOTIFICATION_CLIENT_MAIL_RESULT_PLACE`, `above`
  or `below`, no default). With `above` a result a sender forged never counts.
- `calendar list-events` / `list_events()`: read-only list of the events in a time range
  (title, start, end, all-day, busy or free) over every calendar the account sees. The
  result names the calendars it searched.

## [0.10.1] - 2026-12-25

### Fixed

- `strip_quoted()` / `extract_reply_body()` show every line of a reply, also answers
  written between or below quoted lines; everything after the first quote was lost.
  The quoted line directly above each answer is kept, shortened to 100 characters.
- Text dropped below a quoted head without `>` marks (Outlook, forwarded mail) is
  announced: `[text below the quoted head was not shown (N lines)]`.
- HTML-only replies: the lines of a `<blockquote>` count as quoted; `plain_text()`
  starts them with `> `.
- A line of the writer that only resembles an attribution ("On it.", a date with a
  colon, `--` without the trailing space) is no longer cut.

## [0.10.0] - 2026-12-25

### Added

- Agent notices can go out through a built-in SMTP profile
  (`notification.agent_update.smtp_profile`, `--smtp-profile`) instead of an external
  `send_script`; attachments work on both ways.
- `SCITEX_NOTIFICATION_PROFILE_<NAME>_PASSWORD_COMMAND`: a command, run without a shell,
  whose standard output is the password. Errors name the variable and the exit code,
  never the output.

### Changed

- CI: the checks (tests, import, audit, docs) run on GitHub's own machines when the organization
  variable `CI_CHECKS_RUNS_ON` says so. Releases stay on our runners.
- `calendar add-milestone` sets no event colour any more: the calendar's own
  colour shows. `--color-id` still sets one.
- `notify()` and `send_gmail()` have no built-in default for the mail server. Set
  `SCITEX_SCHOLAR_FROM_EMAIL_SMTP_SERVER` (or pass `smtp_server=` to `send_gmail()`);
  without it they raise `ValueError`. A `@gmail.com` sender needs no setting.

### Security

- `send_gmail()` and `notify()` verify the mail server's certificate and host name before the password is sent.
- `GuardedIMAP4_SSL` verifies them too when no `ssl_context` is given.

### Fixed

- `notify()` and `send_gmail()` return `True` or `False`; a failed send was only logged.
- `alert()` logs why each backend failed when none delivered; it returned `False` silently.
- `alert()` inside a running event loop (notebook) raises the backend's own error.
- `timeouts` in the config and `SCITEX_NOTIFICATION_TIMEOUT_{MATPLOTLIB,PLAYWRIGHT}` set the popup time.
- `agent_inbox_watch.minutes` and `SCITEX_NOTIFICATION_AGENT_INBOX_MINUTES` set the step of `email show-cron`.
- The description of the MCP tool `notify` no longer promises a fallback or SMS.
- `--help` names the real config precedence, the explicit-only backends and the Telegram polling switch.
- Skill pages and docs name the email and Telegram variables the code reads.
- Skill pages, README and docs: a backend list stops at the first success, and `level` never phones.
- Skill pages: return values and errors of `alert()`, config precedence, the required
  `send_script`, the `notices rescue` variables, explicit-only backends, `docs list|get`.

## [0.9.22] - 2026-12-24

### Added

- `mail-moves apply PLAN.csv`: move mails named one by one from one pinned folder
  into another (both given by the launcher), for example back out of Trash. UID
  MOVE only, a dry run without `--yes`, a log, both folders read back. The guard
  can allow making exactly one named folder; DELETE and RENAME stay refused.
- Notice filing can wait (`only_seen`, `min_age_hours`) and leave open questions
  and flagged notices in INBOX (`keep_open_questions`); `"/"` files into the
  parent itself; notices from `<name>+<agent>@<domain>` are recognised.

### Fixed
- `scitex-notification skills install` put the skills into the old folder
  `~/.scitex/dev/skills/`. It now puts them into
  `~/.scitex/skills/notification/public/` and links them into `~/.agents/skills/`
  (read by Codex) and `~/.claude/skills/`. The old folder is used only with a
  scitex-dev older than 0.70.

## [0.9.21] - 2026-12-24

### Added
- `scitex-notification mail-tags add|remove PLAN.csv`: our own tags (IMAP keywords) on
  mails that a list names one by one. A dry run without `--yes`; nothing is moved,
  deleted or marked read; a folder that was renumbered since the list was made is
  refused.

### Changed
- The IMAP guard refuses arguments with control characters, and `BINARY[...]` fetches
  like `BODY[...]` ones.

## [0.9.20] - 2026-12-24

The first published version since 0.9.14.

### Fixed
- Word, Excel, PowerPoint and OpenDocument attachments keep their file type on a
  machine without a list of its own; they were sent as unknown files there.

## [0.9.19] - 2026-12-24 [not published]

### Added
- `send_email(header_from=...)`: show a `+tag` variant of the sending mailbox in
  `From` (login and envelope sender unchanged, `Reply-To` is the mailbox), so mail
  apps that show their address-book name still tell several senders apart.
- Reply body of received mail in the package:
  `scitex_notification._inbound.extract_reply_body` (with `plain_text`,
  `strip_quoted`, `limit_body`, `load_inbox_config`, `InboxConfig`), moved
  from the private email-notify skill script with the same quote and
  attribution stripping. The body is never shortened by default; the optional
  limit `notification.inbox.max_body_chars` (default `null`) lives in
  config.yaml, and a cut always ends with a notice naming the key and the
  original length.
- Documents in both directions through one interface, by `pdf` (email
  attachment or drop folder, no contract) or `fax` (email-to-FAX gateway
  `<number>@<domain>`, or a provider API through an adapter; Sinch Fax API v3
  included). `send_document` / `send_fax` validate the recipient (E.164 and
  Japanese domestic numbers), render the exact A4 pages (FAX: 200 dpi
  black/white, >= 10.5 pt Japanese font, cover sheet), apply a per-profile
  rate limit, and record each job and an audit line; `get_document_status`
  polls provider jobs. `receive_documents` / `receive_from_*` ingest PDF/TIFF
  from a drop folder, a Maildir/mbox/IMAP folder (read-only), a mail, or a
  provider webhook, returning sha256, pages, sender and time. Profiles come
  from `{~,project}/.scitex/notification/config.yaml` and
  `SCITEX_NOTIFICATION_DOCUMENT_*`; secrets are refused in config files.
  CLI `document send|receive|show-status|list-jobs|show-profile|check-number`,
  MCP `document_*` tools, skill leaf 24. New `documents` extra (Pillow).
  No OCR in this package.

### Changed
- Notice HTML part, so topics stand apart on a phone: DONE/RUNNING items are
  spaced apart, the headline of an item with sub-items is bold, and its
  sub-items are indented in a smaller font under a thin left rule.

## [0.9.18]

### Changed
- Notice subjects are rendered as `[SciTeX-<agent>] <KIND>: <title>` (was
  `[SciTeX][<agent>] <KIND>: <title>`; operator's order, 2026-12-21). The
  old form is still accepted wherever a subject is parsed: `validate_message`
  (normal and `reply=True`, agent check included) and `reply_subject`, so
  replies to old threads keep validating and threading. The agent name rule
  is unchanged and may contain `-`: `[SciTeX-cc-affairs]` names `cc-affairs`.
- Inbox routing reads a notice subject tag (either form) as naming its
  agent, so `Re: [SciTeX-office] ...` routes to `office` by tag.

## [0.9.17]

### Changed
- `notices rescue` (junk folder to INBOX) now needs a pinned authentication
  server: `SCITEX_NOTIFICATION_FILING_AUTHSERV` / `rescue_notices(...,
  authserv=...)`. The topmost Authentication-Results header must carry
  exactly that authserv-id; any other server's header, or none, verifies
  nothing, and a run without the pin is refused before the server is
  contacted. Any `fail` anywhere in that header (softfail and permfail
  included) disqualifies the message.
- A second way to be verified, beside the unchanged aligned `dkim=pass` /
  `dmarc=pass`: `auth=pass` together with `smtp.auth` equal to the sender's
  whole address (quotes stripped, case folded; `auth=pass` alone, no
  `smtp.auth`, or any other login gives nothing), and only when the topmost
  Received header was written by the pinned server for an authenticated
  session (`with ESMTPA` / `ESMTPSA`, RFC 3848). This is how the mail server
  records notices our own sender submits to it. It is only as strong as
  that sender's password.
- `--why` also reports the topmost header's authserv-id, whether it is the
  pinned one, and the topmost Received header's `by` host, `with` protocol
  and whether that marks an authenticated session. Comments are dropped, so
  no client address is shown.
- The reading of these headers moved to `_notice_filing/_rescue_auth.py`.

## [0.9.16]

### Added
- `drafts trash --mailbox <Drafts|Drafts/Send Later> --uid N [--uid N ...]
  [--yes]` and `trash_drafts`: the mailbox owner asked that agents can move
  and remove drafts (2026-12-06); his standing rule for mail tools is
  everything except sending and hard deletion, Trash allowed. The named
  messages are moved to the server's Trash folder with `UID MOVE` (without
  MOVE: `UID COPY`, `UID STORE +FLAGS.SILENT (\Deleted)` and `UID EXPUNGE`
  of those UIDs; with neither MOVE nor UIDPLUS the run is refused). Trash is
  never expunged. A dry run unless `--yes`; afterwards the message must be
  gone from the source and present in Trash by Message-ID, and the JSON
  says so. Refused: any other source folder, an ambiguous Trash folder, a
  draft naming the protected keeper address, and a message that changed
  between its inspection and the move.
- `drafts set-cc --mailbox ... --uid N --cc 'addr[, addr]' [--yes]` and
  `set_draft_cc`: set the Cc header of an existing draft, also one already
  scheduled with the Thunderbird Send Later add-on. Only the Cc header is
  spliced into the raw bytes (`splice_cc`); the body, every other header
  (all `X-Send-Later-*`, `X-Mozilla-*`, `X-Identity-Key`, `X-Account-Key`,
  Message-ID, Date, From, To, Subject, the MIME structure), the flags and
  the internal date are kept. The copy is appended to the same folder,
  read back and checked, and only then is the original moved to Trash;
  when a check fails nothing is removed. The verb never adds or changes an
  `X-Send-Later-*` header, so it cannot schedule or reschedule a message. A
  draft Send Later sends within 10 minutes is refused, because for a moment
  both copies exist.
- Guard: `approve_draft_trash(uids, source, trash)` allows SELECT of that
  one source folder and the UID move commands for those UIDs into Trash
  only, and only while that folder is the one the session opened with
  SELECT. `approve_draft_append(folder, flags=...)` allows one APPEND with
  exactly the flags of the draft being copied, never `\Deleted`. Everything
  else stays refused before it reaches the wire.

### Not verified
- Whether the Send Later add-on on the owner's laptop picks up the
  re-appended copy and sends it at the scheduled time. It reads the
  `X-Send-Later-*` headers, which the copy keeps byte for byte, but this was
  tested against a loopback IMAP server only, not his Thunderbird profile.
  Neither verb has been run against the real mailbox.

## [0.9.15]

### Fixed
- `drafts put --to 'Name <addr>'` with a non-ASCII display name wrote the
  whole text, address included, as one RFC 2047 encoded-word: a display name
  with no address, which Thunderbird marks as an invalid recipient
  (`山口 様 <a@host> <>`). Recipients are now parsed into name and addr-spec,
  the addr-spec is validated (ASCII, dotted domain), and each mailbox is
  written separately with only the name encoded. The header is parsed back
  and must yield exactly the validated addresses. Input without a valid
  address is refused with exit 2; nothing is placed.

### Added
- `drafts put --cc` (repeatable, comma separated) and `build_draft(cc=...)`:
  a `Cc` header, parsed and validated like To. `--to` is repeatable too. The
  JSON summary reports `cc`. Nothing else changes: one APPEND into Drafts,
  no send path.

## [0.9.14]

### Fixed
- `notices rescue` refused to run on the operator's mailbox: it holds `junk`
  and `Junk` side by side and the junk folder name was matched ignoring
  case. The name is now matched exactly, and
  `SCITEX_NOTIFICATION_FILING_JUNK` may name several folders, one per line;
  each is read on its own and reported as one entry of `folders` in the
  JSON output.
- A junk folder name that is, or lies under, INBOX, Sent, Drafts, Trash,
  Archive or the filing parent is refused before any folder is opened. That
  check ignores letter case, whitespace and hierarchy delimiters
  (`is_reserved_folder`); matching the source folder itself stays exact.

## [0.9.13]

### Added
- `notices rescue` and `rescue_notices`: the operator's mail server files
  some agent notices as spam, so they never reach his INBOX; he asked that
  agents can see the junk folder and move mail out of it (2026-12-06). It
  opens the one pinned junk folder (`SCITEX_NOTIFICATION_FILING_JUNK`) and
  moves our own, authenticated notices to INBOX with `UID MOVE`, keeping the
  flags: single From is the notice sender, To/Cc is the mailbox owner, and
  the receiving server's topmost `Authentication-Results` holds no failure
  and a `dkim=pass` or `dmarc=pass` for the sender's domain
  (`sender_verified`, the inbox reader's check plus alignment). A message
  with our From that is not authenticated is listed as unverified and never
  moved: it is forged, or a fault in how we send. A dry run
  unless `--yes`. It lists date, From and Subject of our notices; `--all`
  lists the other mail in junk the same way, which never moves. `--why`
  shows the filter-added header lines (`X-*spam*`, `Authentication-Results`,
  ...) of up to three of our own notices. No body is read; mail naming a
  protected address is counted only; no COPY, STORE or EXPUNGE; no folder is
  created or removed.
- The knob `notification.junk_rescue.enabled` (default false) and `--auto`,
  for running the rescue after each send: with `--auto` nothing is contacted
  unless the knob is true.

## [0.9.12]

### Added
- `notices restore` and `restore_notices`: the way back when notice filing is
  switched off. The operator found that filed notices did not show as new,
  had no unread count and were not visible on his phone, and asked for them
  in INBOX again (2026-12-06). It opens each existing subfolder of the pinned
  parent and moves what is in it to INBOX with `UID MOVE`, which keeps the
  flags (read stays read, unread stays unread). A dry run unless `--yes`; the
  dry run reports the message count per subfolder. The source is only a
  subfolder of the parent and the destination only INBOX; a message naming a
  protected address stays where it is; no COPY, STORE or EXPUNGE; no folder
  is created or removed; a server without MOVE is refused. It does not read
  the filing knob, so it works with filing disabled.

## [0.9.11]

### Added
- Inbox routing: `inbox show-config|route|claim|assign|show-claim` and
  `_inbox_routing` (`route_mail`, `decide`, `ClaimStore`, `mail_key`,
  `load_routing_config`). The operator asked to write a new, untagged mail to
  the agents' shared mailbox and have the best-suited agent answer while the
  others ignore it (2026-12-06). Until now every agent's inbox tool listed
  such a mail and none owned it. A pure function names one agent (a tag, else
  keywords, else the dispatcher), and the owner is recorded once with an
  atomic create, so simultaneous claims have one winner and everyone else is
  told who owns the mail. A fallback owner takes a mail left unclaimed for
  `claim_wait_minutes`; only the owner can hand a mail on.
- The knob: `notification.inbox_routing` in
  `~/.scitex/notification/inbox-routing.yaml`, then `config.yaml`, then
  `$SCITEX_NOTIFICATION_CONFIG`. Disabled unless the knob enables it.
- No mailbox is read and nothing is sent by this code. Routing does not
  authenticate: an unthreaded mail remains untrusted data for its owner.

## [0.9.10]

### Added
- `notices list-folders --all-names` and `list_all_folder_names`: every folder
  name the server lists, as the server spells it (`raw`, modified UTF-7) and
  decoded (`name`). The first real run refused because the pinned parent name
  matched no folder, and nothing sanctioned could show how the server spells
  it. One `LIST "" "*"`; no folder is opened (no SELECT, EXAMINE, STATUS,
  FETCH), and no count, flag or message is asked for. The exactly-one-parent
  check of `list-folders` and `move` is unchanged.

## [0.9.9]

### Added
- Notice filing: `notices move [--dry-run] [--yes] [--message-id ID --wait N]`,
  `notices list-folders`, `notices show-config` and `file_notices`,
  `list_filing_folders`, `load_filing_config`, `resolve_folder`. The operator
  keeps a folder per project under one parent folder of his mailbox and asked
  for each agent notice to land in its folder, with the mapping adjustable
  under `~/.scitex/notification` (2026-12-06). A notice is sent as before;
  afterwards it is moved, in the recipient mailbox, from INBOX into the
  subfolder the knob names for its agent (From display name) or subject.
  Delivery never depends on it: a notice that cannot be filed stays in INBOX.
- The knob: `notification.notice_filing` in
  `~/.scitex/notification/notice-filing.yaml` (shared), then `config.yaml`
  (host-private), then `$SCITEX_NOTIFICATION_CONFIG`; project scope is not
  read. Keys `enabled` (default false), `new_mail_only` (default true, for
  sending wrappers), `default_folder`, `backlog_days`, `max_messages`,
  `agents` (glob -> folder) and `rules` (agent glob and/or subject regular
  expression -> folder, first match wins). Scalars resolve as direct -> YAML
  -> environment -> default. An unusable entry refuses the whole knob.
- Bounds: the mailbox, the parent folder name and the sender come from the
  environment only (`SCITEX_NOTIFICATION_FILING_*`), so a launcher pins them;
  there is no option to name a destination. A destination must be an existing,
  selectable subfolder of the one folder named like the parent, without a
  special-use attribute; no folder is created. Only messages whose single
  From is the sender and whose To/Cc names the mailbox owner move; a message
  naming a protected address (`keeper@scitex.ai`) in any address header never
  does. Only header fields are fetched (`BODY.PEEK`).
- IMAP guard: `approve_move(uids, destination)` and
  `check_imap_command(..., move_only=True)`, a narrower allowance than the
  archive's: SELECT and `UID MOVE` of the approved UIDs into the approved
  folder, and nothing else (no COPY, STORE, EXPUNGE). The archive and draft
  allowances are unchanged. A server without MOVE is refused.
- Skill leaf `21_notice-filing.md`, including the caveat that the From
  header is not authenticated (a forged notice is filed like a real one;
  filing only moves it to an existing subfolder).

## [0.9.8]

### Added
- The `notice` validator warns (`NoticeWarning`, never a rejection) about
  a relative path with two or more separators (`03_programs\x\a.pdf`,
  `company/10_operations/mail/`): only a full path becomes a link.
  `notice_warnings(body)` returns the advice as text.
- Notice HTML part: a POSIX path of the sending host (`/home/x/a.pdf`,
  `~/a.pdf`) becomes a link to the Windows path the reader sees, when the
  new knob `notification.html.path_map` (`from`, `to`, optional `hosts`
  globs) covers its prefix; the visible text and the plain-text part are
  unchanged (operator's request, 2026-12-06: every path in a notice is a
  link). `map_posix_path` and `local_path_map` are exported.
- `~/.scitex/notification/notice-filing.yaml` is read as the shared,
  lowest-precedence local config file, below the host-private `config.yaml`.

### Changed
- An http(s) URL in a notice now ends like a bare path does: a trailing
  `.` `,` `)` or a following `。` `）` `」` is no longer part of the link.
- An http(s) URL with `user:password@` or a credential-like query
  parameter is not linked.

## [0.9.7]

### Added
- `drafts show --mailbox M --uid N [--json]` and `show_draft`: one draft's
  headers and text body, read-only. With Send Later a queued message is
  re-saved by Thunderbird without `X-SciTeX-Draft-Id` and with a new
  Message-ID, so `drafts list` could not say which of two placed versions was
  queued; the only way to tell is the wording (operator's request,
  2026-12-06). Only the Drafts folder and its Send Later subfolder can be
  read; any other folder is refused. One `UID FETCH` with
  `RFC822.SIZE BODY.PEEK[]<0.1048576>`: no flag changes, attachments are named
  and never decoded, a longer message is marked `truncated`. No guard change.
- `show_draft` refuses, whole, a draft whose To, Cc or Bcc names a
  protected recipient (`PROTECTED_RECIPIENTS`, a package constant with no
  option or variable to change it): a half-written reply to the approval
  keeper carries a one-time code and must not be readable by an agent.

## [0.9.6]

### Added
- `drafts list` marks drafts scheduled with the Thunderbird Send Later add-on.
  The add-on keeps a scheduled message in the Drafts folder, where it looked
  like any other draft (operator's request, 2026-12-06). A draft carrying
  `X-Send-Later-At` is now listed, whether this tool placed it or not, with
  `⏰ send-later 2026-12-07 08:30 JST` (`--tz`, default `Asia/Tokyo`) and
  `(recur: <spec>)` from `X-Send-Later-Recur`. A send time that cannot be
  parsed is shown as written (`UNPARSED '...'`), never dropped.
  `--scheduled` / `--unscheduled` filter the list; `--json` entries gain
  `send_later` (`null`, or `at` in UTC, `recur`, `raw`) and the result a
  `scheduled` count.
- `drafts list` also reads Send Later's subfolder of Drafts. With the add-on's
  "Store scheduled messages in subfolder" setting the scheduled messages are
  not in Drafts itself but in a child folder (default name `Send Later`). It
  is found in the LIST response as the Drafts folder + the delimiter the
  server reports + the name (`--send-later-folder`, or
  `SCITEX_NOTIFICATION_DRAFTS_SEND_LATER_FOLDER`; `''` skips it) and examined
  read-only. The text output names the folders examined and says when the
  server has no such subfolder; each line starts with `[mailbox]`; `--json`
  gains `mailboxes` and `send_later_mailbox`. A subfolder that exists but
  cannot be opened fails with exit 2 instead of reporting no scheduled
  drafts. For the subfolder the output also says whether it is subscribed
  (LSUB; a mail client hides an unsubscribed folder), how many messages it
  holds, and names any folder of that name elsewhere in the hierarchy
  (`send_later_subscribed`, `send_later_messages`, `send_later_elsewhere`).
  New: `scan_drafts`, `find_drafts_subfolder`, `find_same_named_mailboxes`,
  `SEND_LATER_FOLDER`.
- `list_drafts` entries gain `send_later`; `draft_id` is `""` for a scheduled
  draft this tool did not place. Still read-only: one more
  `UID SEARCH HEADER`, the same `BODY.PEEK` header fetch.

## [0.9.5]

### Fixed
- A `scitex-open:` link to a path with a non-ASCII name did nothing when
  clicked in Thunderbird. Thunderbird decodes the percent-escapes of non-ASCII
  characters before it starts the handler, so the handler received
  `.../Thunderbird_ショートカット一覧_20261205.pdf` instead of the
  `%E3%82%B7...` the notice carried (operator's click, 2026-12-05, Thunderbird
  153.8.0 ESR). A path that would need any percent-escape (a space, a
  non-ASCII character, a reserved character) is now linked as
  `scitex-open:///b64/<base64url of the UTF-8 path, no padding>`, which holds
  nothing a mail client can decode. A path made only of
  `A-Z a-z 0-9 _ . ~ -` and separators keeps the readable
  `scitex-open:///C:/dir/a.pdf`.

### Changed
- `win_path_link(path, scheme="scitex-open")` returns the `b64` form for such
  paths. `scheme="file"` (the default of the function), UNC paths, `file://`
  URLs, the link text and the plain-text part are unchanged. What an author
  writes in a notice is unchanged: the plain Windows path.
- A `scitex-open` handler must read the `b64` form
  (contract in `18_notice-file-links.md`). Links sent by 0.9.4 are
  percent-encoded; a handler should keep reading them.

## [0.9.4]

### Changed
- The notice HTML part links a drive-letter path as `scitex-open:///C:/...`
  instead of `file:///C:/...`. Mail clients refuse to follow `file:` links from
  a message (Thunderbird bug 538122); `scitex-open:` is handed to a handler
  registered on the reader's machine, which shows the file or folder in
  Explorer (contract in `18_notice-file-links.md`; the package ships no
  handler). UNC paths and `file://` URLs written in the text remain `file:`
  links. The link text and the plain-text part are unchanged.

### Added
- `SCITEX_NOTIFICATION_LOCAL_LINK_SCHEME` and `notification.html.
  local_link_scheme` in `config.yaml` (`scitex-open`, the default, or `file`
  for the 0.9.2 links). An unknown value raises `ValueError`.
- `win_path_link(path, scheme="scitex-open")` returns `scitex-open:///C:/...`
  for a drive-letter path; the default result is unchanged.

## [0.9.3]

### Added
- Nested items in the `notice` template. A DONE or RUNNING item may carry one
  level of sub-items. Structured data: an item is a string or a mapping
  `{"text": ..., "sub": [...], "ordered": bool}`. Plain text: sub-items sit
  under their item, indented four spaces, all `- ` or all `1. `, `2. ` ....
  The HTML part renders them as a `<ul>`/`<ol>` inside the parent `<li>`.
- A string item that starts with two spaces is a sub-item of the item before
  it (the convention in use before this release, which rendered flat). When
  every such line of one item is numbered `1)`/`1.` in sequence the list is
  ordered; otherwise a leading `-`/`*`/`•` is dropped.
- Inline code in the HTML part: text between backticks becomes a monospace
  `<code>` element with a light background. A span of at most 32 characters
  does not wrap; a longer one may wrap anywhere. A sub-item that is one code
  span becomes a `<pre>` block. The plain-text part keeps the backticks.
- The MCP tool `notification_send_agent_update` accepts the mapping form in
  `done` and `running`.
- Skill leaf `19_notice-sub-items.md`.

### Notes
- Line limits: an item and each of its sub-items count as one content line
  each toward `NOTICE_MAX_LINES` (40); each line, with its indent, is at most
  `NOTICE_MAX_LINE_CHARS` (200). Sub-items do not nest further.
- Code text is escaped and linked by the same function as other text; no
  notice text reaches the HTML part as markup.
- Existing notices validate and render as before, except that a line indented
  four spaces under an item is now a sub-item instead of a violation.

## [0.9.2]

### Added
- The notice HTML part links local files and folders, so a reader opens them
  with one click. Linked forms: a Windows path (`C:\Users\x\Downloads\dir\`,
  `U:/home/x/a.pdf`), a UNC path (`\\server\share\dir` ->
  `file://server/share/dir`) and a `file://` URL. The `href` is the
  `file:///C:/...` form with spaces and non-ASCII names percent-encoded
  (UTF-8); the link text stays the path as written. The plain-text part is
  unchanged.
- A bare path ends at whitespace, at `< > " ' ` | * ?`, at a full-width bracket
  or at `、。，．；：！？`; trailing `. , ; : ! ?` and an unbalanced closing
  `) ] }` stay outside the link. A path with spaces is written between angle
  brackets: `<C:\My Files\a b.pdf>`.
- `win_path_link(path) -> str`: the `file://` URL of an absolute Windows or UNC
  path; `ValueError` for anything else.
- Skill leaf `18_notice-file-links.md`.

### Changed
- HTML links are found in the text as written, then escaped, instead of in the
  escaped text. An http(s) URL followed by a quote no longer takes the quote's
  entity into its link. Relative paths, POSIX paths and other URL schemes are
  never linked.

### Notes
- Notice validation is unchanged (one line per item, at most 200 characters).
- Whether a mail client opens a `file:` link on click is client-dependent;
  verify by test. Thunderbird: see Bugzilla bug 538122 (REOPENED),
  https://bugzilla.mozilla.org/show_bug.cgi?id=538122.

## [0.9.1]

### Added
- Notice KINDs `AWAITING-OPERATOR` (the agent's part is done; blocked on an
  operator action such as sending a prepared email, signing or reviewing; no
  question) and `AWAITING-CLIENT` (blocked on an external party's reply; no
  operator action). `NEEDS-YOU` stays the only KIND for decisions with
  numbered questions. Accepted by `render_template`/`validate_message`
  (including `reply=True` subjects), `send-agent-update --kind`, the
  standalone `send_agent_update.py --kind` and the
  `notification_send_agent_update` MCP `kind` enum.
- `NOTICE_KINDS` is ordered most urgent first (NEEDS-YOU, AWAITING-OPERATOR,
  STOPPED, AWAITING-CLIENT, DONE, FYI) and is now the single source for the
  CLI choices and the MCP enum.

## [0.9.0]

### Added
- Email drafts, placed and never sent: `build_draft`, `put_draft`,
  `list_drafts`, `connect_drafts_imap` and the `scitex-notification drafts
  put|list` CLI. A draft is built with the package MIME builder, gets
  `Message-ID`, `Date` and `X-SciTeX-Draft-Id`, and is IMAP-APPENDed with
  `\Draft` to the folder the server marks `\Drafts` (SPECIAL-USE; else one
  unique well-known name; never created). A duplicate draft id is refused
  before any write. Each append is logged (UID, UIDVALIDITY, SHA-256 of the
  Message-ID, draft id, time) to a 0600 file. `list_drafts` is read-only.
- Guard: `approve_draft_append(folder)` opens exactly one APPEND, into that
  folder only and with `\Draft` (plus `\Seen`) only. Every other write
  (STORE, COPY, MOVE, EXPUNGE, SELECT, CLOSE, CREATE, DELETE, RENAME, UID
  writes, APPEND elsewhere) stays refused before it reaches the wire.

### Fixed
- Guard: a refused APPEND no longer leaves imaplib's pending literal behind,
  which made the next command on the connection send the refused message
  bytes as its literal.

## [0.8.3]

### Fixed
- The CLI-audit owner dictionary now ships in the wheel as
  `scitex_notification/_cli_audit_dict.yaml`. scitex-dev audit-cli reads an
  installed package's dictionary when its CLI is mounted under the scitex
  umbrella, so `scitex notification email` no longer fails the umbrella's
  quality audit ('email' not in catalog). The repo-tree
  `.scitex/dev/cli-audit-dict.yaml` keeps the same vocabulary; a test
  enforces that the two match.

## [0.8.2]

### Fixed
- Outgoing MIME structure: inline images now sit in `multipart/related`
  around the HTML part only, inside `multipart/alternative`; files stay in
  the top-level `multipart/mixed` with `Content-Disposition: attachment`.
  Previously `multipart/related` wrapped the whole alternative.
- Attachment names keep letters and digits of any script (a Japanese PDF
  name was replaced by `attachment.pdf`); non-ASCII names are sent
  RFC 2231-encoded in Content-Disposition `filename` and Content-Type `name`.
- A test parses the produced bytes and pins the structure.

## [0.8.1]

### Added
- `extract_message_images(message, fetch_remote=None)`: every image a
  received message carries, typed by its bytes: attachments, inline parts
  with or without `Content-Disposition`, `cid:` pictures in
  `multipart/related` (iPhone Mail, Apple Mail, Gmail), parts mislabelled
  `application/octet-stream`, HEIC/HEIF (converted to PNG with the new `heic`
  extra, `pillow-heif`; kept as HEIC without it) and remote
  `<img src="https://...">` pictures that plain text shows only as
  "View image". Same size (15 MiB) and count (8) limits for every kind;
  duplicates are reported once.
- `fetch_remote_image(url, max_bytes)`: https on port 443 only, public
  addresses only (checked before each connection and on every redirect, at
  most 3), no cookies or credentials, 20 s timeout, size-capped, content
  must be an allowed image. Callers decide trust first.
- `archive_processed(..., require_seen=False)`: for readers whose cursor is
  the record of what was read (BODY.PEEK never sets `\Seen`); the explicit
  UID/date bound still applies.



### Added
- Reply threading: `send_email(..., in_reply_to=, references=)` (and the
  internal `_send_email`) set `In-Reply-To` and `References`, so a message
  lands in an existing conversation. Helpers `reply_subject` (exactly one
  `Re: `, existing reply/forward prefixes stripped, Japanese included),
  `thread_references` (parent chain + parent, deduplicated, root kept when
  trimmed to 20) and `reply_headers` (checked header values). Invalid IDs
  raise `ValueError` before any SMTP traffic.
- The `notice` template accepts a reply subject with `reply=True`
  (`validate_message("notice", subject, body, agent=..., reply=True)`):
  `Re: ` plus a valid notice subject (the thread's original). The subject's
  KIND then belongs to the thread's first notice, so the KIND-vs-NEEDS YOU
  consistency rules are not applied to it; every body rule still is.

## [0.7.0]

### Added
- `archive_processed`: opt-in move of already-processed mail (UID at or
  below a reader's cursor, read, before an explicit UID/date bound, accepted
  by an `include` filter) into the folder the server marks `\Trash`
  (RFC 6154 SPECIAL-USE; a single well-known name such as `Deleted Items` or
  `削除済みアイテム` as fallback). Dry run by default (EXAMINE, nothing
  changes); `describe_plan` lists what would move and why the rest is
  skipped.
- `UID MOVE` when offered, else `UID COPY` + `\Deleted` + `UID EXPUNGE` of
  exactly those UIDs (UIDPLUS); a server with neither is refused. Never
  deletes permanently; a changed UIDVALIDITY is refused.
- `GuardedIMAP4_SSL` / `GuardedIMAP4` and `check_imap_command`: an IMAP
  client that refuses STORE, COPY, MOVE, EXPUNGE, APPEND, SELECT, CLOSE and
  `\Seen`-setting fetches before they reach the wire, except a narrow,
  revocable allowance for an approved archive.
- Each archived UID is logged with its UIDVALIDITY and a SHA-256 of its
  Message-ID to a 0600 JSONL file.

## [0.6.0]

### Added
- Email attachments: `send_email`, `send_with_profile` and the email backend
  take `attachments` (paths or `Attachment`). PNG/JPEG/WebP images are shown
  inline in the HTML part by `Content-ID` (`multipart/related`); PDFs are
  attached (`multipart/mixed`). The plain-text part is unchanged.
- Checks, all collected into one `AttachmentError` before any SMTP traffic
  (also on `dry_run`): at most 8 files, 10 MiB each, 20 MiB total; type
  sniffed from the bytes must match the extension; filenames sanitised to an
  ASCII basename; final symlinks refused. Public helpers: `Attachment`,
  `make_attachment`, `load_attachment`, `check_attachments` and the
  `MAX_*` limits.
- `--attach PATH` (repeatable) on `send-email` and `send-agent-update`;
  `attachments` on `deliver_agent_notice` and the
  `notification_send_agent_update` MCP tool. The agent-update route checks
  the files, then forwards absolute paths to the operator client.
- `send_with_profile` dry runs report each attachment's name, type and size.

## [0.5.0]

### Added
- Reusable agent notice delivery: `build_agent_notice` / `deliver_agent_notice`
  (Python API), `scitex-notification send-agent-update` (CLI), and
  `notification_send_agent_update` (MCP). One shared implementation renders
  the `notice` template and delegates to the installed signed operator
  client, which owns the fixed sender, recipients, receipts and dedupe.
  MCP defaults to dry-run; a real send needs `dry_run=false` and an event id.
- Read-only agent-inbox watch: `check_agent_inbox` / `agent_inbox_cron_line`
  (Python API), `scitex-notification email check-inbox` and `email show-cron`
  (CLI). It classifies threaded operator replies without sending, moving,
  deleting or flagging mail; `show-cron` prints a crontab line and installs
  nothing.
- Local-file configuration in the canonical two-scope layout (project
  overrides user, `SCITEX_DIR`-aware) with namespaced env overrides. The
  library contains no host-specific client paths or credentials; both
  features resolve their client paths from private config.
- Package skills now document the verified CLI/MCP surface and carry the
  reusable operator-email trust rules.

### Fixed
- Skill docs named commands that do not exist (`send-notification`, `config`,
  `backends`, `mcp show-installation`) and an obsolete MCP prefix table; they
  now match `scitex-notification --help` and `mcp list-tools --json`.

### Added
- Docs: "Google Calendar Channel Setup" guide (`docs/sphinx/calendar_setup.rst`):
  Google Cloud API / audience / Desktop client, host secrets layout,
  authorize over a forward or reverse SSH tunnel, the Testing-mode ~7-day
  refresh-token expiry, and a troubleshooting table. Linked from the README
  and the `calendar-milestones` skill.

## [0.4.0]

### Added
- Google Calendar milestones: `add_milestone` / `scitex-notification calendar
  add-milestone` write one zero-duration entry (start == end, Asia/Tokyo),
  Free, Private, reminders off, calendar colour when it is SciTeX navy else
  event colour 9. Before writing it verifies the token's account equals
  `SCITEX_NOTIFICATION_GCAL_ACCOUNT`, resolves the calendar by exact name with
  write access, and reports an entry with the same title at the same second
  as `exists` instead of writing it twice; after writing it reads the event
  back and raises `CalendarError` on any broken rule. `--dry-run` runs every
  check read-only; `--offline` prints the event body. `calendar authorize`
  is the one-time owner consent (installed-app OAuth with PKCE on loopback,
  scopes `calendar.calendarlist.readonly` + `calendar.events`), storing the
  refresh token 0600 only after the account check. `calendar list-calendars`
  lists names, colours and descriptions. Standard library only.

### Changed
- Configure subprocess coverage declaratively via coverage.py `patch = ["subprocess"]`; `tests/conftest.py` no longer writes a `*_subprocess_coverage.pth` shim into site-packages or overwrites caller-owned `COVERAGE_PROCESS_START` / `COVERAGE_FILE`.

## [0.3.2]

### Added
- Email profiles accept `SCITEX_NOTIFICATION_PROFILE_<NAME>_PASSWORD_GPG`
  (plus optional `_GNUPGHOME`): a gpg ciphertext of the SMTP password,
  decrypted into memory with `gpg --batch` at `get_profile` time. It never
  prompts; a missing key or a passphrase-protected key is a `ProfileError`
  naming the variable and gpg's exit code. Exactly one of `PASSWORD`,
  `PASSWORD_FILE`, `PASSWORD_GPG` may be set. This moves the in-memory gpg
  decrypt that scitex-storage's alarm carried privately into the profile,
  so every ops job on a host shares one encrypted credential.

## [0.3.1]

### Fixed
- `send_email` / the email backend with several recipients in `to`
  (`"a@x.org, Name <b@x.org>"`): 0.3.0 passed the whole string as ONE envelope
  recipient, which a real SMTP server rejects, so the mail reached nobody. Each
  address now gets its own RCPT, parsed the way the `To` header is read. A `to`
  with no address raises `ValueError`.

## [0.3.0]

Readable `notice` layout. Breaking for hand-written notice bodies: the 0.2.x
layout is now rejected (with messages naming the new form); data rendered
with `render_template("notice", ...)` needs no change.

### Changed
- `notice` layout: section headers `■ NEEDS YOU` / `■ DONE` /
  `■ RUNNING (no action needed)`; one blank line between sections, between
  questions and before the footer; each question a numbered block with one
  option per line (`   A) ...`), then `   -> recommend: X` and
  `   reply: "N X"` on their own lines; bullets indented (`  - ...`); the
  footer separated by a rule (`NOTICE_RULE`, 40 x `─`; a hand-typed rule of
  10-80 `─` or `-` is accepted). The validator stays strict on structure:
  blank lines only where the layout puts them, option letters in order,
  the reply line must accept the recommendation, no tabs.
- `NOTICE_MAX_LINES` is now 40 and counts content lines only (questions,
  options, recommendation/reply lines, bullets); blank lines, headers, the
  rule and the footer are not counted.

### Added
- HTML alternative: `render_message_html(name, subject, body)` validates a
  message and renders it as HTML with the same structure (headings, ordered
  question list with options, bullet lists, `<hr>` before the footer; all
  text escaped, http(s) URLs linked). `register_template(..., html=)`
  registers a template's HTML renderer.
- `send_email(..., html_body=)` and `send_with_profile(..., html_body=)`
  send `multipart/alternative` (plain text first, then HTML).
- Constants `NOTICE_SECTION_MARK` and `NOTICE_RULE`.

## [0.2.12]

First published release of the 0.2.10 / 0.2.11 work below: both tags exist
but neither reached PyPI. The release pipeline's SIF scripts were stale
(copied from another package; they required a Spartan-only apptainer shim
and wrote to `/data`), so every test leg failed before building.

### Fixed
- Release pipeline: port the host-agnostic SIF scripts used by
  scitex-logging (apptainer from the shim or PATH, job-owned RUNNER_TEMP
  scratch, digest-verified image via `SCITEX_CI_SIF_SHA256`).

## [0.2.11]

Tagged, never published (see 0.2.12). Contents below.

### Security
- STARTTLS now verifies the SMTP server certificate and host name
  (`ssl.create_default_context()`). Before, `starttls()` ran without a
  context, so an interceptor could present any certificate and receive the
  SMTP password. `send_email` / `send_with_profile` accept `ssl_context=`
  for a private CA. A relay with an untrusted certificate now fails with
  `ssl.SSLCertVerificationError` instead of sending.

### Added
- Message templates: `render_template(name, data) -> (subject, body)`,
  `validate_message(name, subject, body, **context)`,
  `register_template(name, render, validate)`, `list_templates()`,
  `load_message_data()` (dict / JSON / YAML) and `MessageFormatError`
  (lists every violation). Built-in `notice` template: subject
  `[SciTeX][<agent>] <KIND>: <title>` (NEEDS-YOU / DONE / STOPPED / FYI),
  sections NEEDS YOU / DONE / RUNNING (no action needed) in order, numbered
  questions with `-> recommend:` and `reply: "N X"`, footer
  `agent: | host: | card/PR:`, at most 20 lines, credential-shaped text
  refused.
- Email profiles: `get_profile(name)` reads
  `SCITEX_NOTIFICATION_PROFILE_<NAME>_{FROM,FROM_NAME,TO,SMTP_HOST,SMTP_PORT,PASSWORD,PASSWORD_FILE}`
  (password file must be owner-only); `send_with_profile(profile, subject,
  body, *, message_id, dedupe_key, dedupe_window_s, dry_run, template)`
  validates, de-duplicates, then sends. A profile never borrows the generic
  `SCITEX_NOTIFICATION_EMAIL_*` credential chain.
- `RateLimiter(window_s, state_dir=None, max_events=1)` with `allow` /
  `peek` / `hold` / `suppressed_count`: per-key repeat suppression in
  owner-only files under `flock`, shared across processes.
- `send_email(..., from_name="Display Name")`: the From header becomes
  `"Display Name" <from_addr>` (RFC 2047 for non-ASCII; CR/LF rejected).
  SMTP login and envelope sender stay the bare address.
- CLI: `list-templates`, `render-message`, `validate-message`,
  `show-profile`, `send-email` (exit 2 on invalid input). MCP:
  `notification_render_message`, `notification_validate_message`.
- `send_email(..., message_id="<local@domain>")`: an optional caller-chosen
  `Message-ID` header, so a sender can later match replies by their
  `In-Reply-To` / `References` headers. Malformed values (including any
  CR/LF) raise `ValueError`. Omitted, the submission server assigns one as
  before.

## [0.2.9]

### Added
- Public `send_email(to, subject, body, *, from_addr=, password=, smtp_host=, smtp_port=)`
  at the package top level — a side-channel-free SMTP send that takes an
  explicit, coherent credential set. Unlike the env-driven `EmailBackend`
  (whose independent `from`/`password` fallback chains can pair a sender from
  one identity with a password from another), the caller supplies all fields,
  so the SMTP login is always coherent. Used by scitex-agent-container's OAuth
  login-relay to email the auth URL from `agent@scitex.ai`.

## [0.2.5]

- Initial CHANGELOG entry — see git log for prior history.
