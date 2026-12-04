# Changelog

All notable changes to `scitex-notification` are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [0.10.0]

### Added
- Mailbox reader, strictly read-only, across every folder (INBOX,
  subfolders, Sent, Drafts, Trash): `email list-folders`, `email search`
  (date window, From / To+Cc / Subject contains, declared attachments),
  `email read` (decoded body: text/plain preferred, else HTML to text;
  ISO-2022-JP including NEC/IBM extension characters, Shift_JIS/CP932,
  UTF-8, base64/QP; RFC 2047 / RFC 2231 filenames), `email
  save-attachments` (0700 dir / 0600 files under
  `~/.scitex/notification/runtime/mail-attachments/<hash>/`, sanitised
  names, `O_EXCL|O_NOFOLLOW`), `email check-sent` (sent / still-in-drafts /
  not-found) and `email list-drafts`. The same operations are available as
  `notification_email_*` MCP tools and from `scitex_notification._mail_reader`.
- `ReadOnlyIMAP4_SSL`: the guard with its archive and APPEND allowances
  sealed. Every read compares `\Seen` before and after.
- Mailbox writer covering everything except sending and permanent deletion
  (operator scope, 2026-12-04): `email move` (UID MOVE; UID COPY only when
  the server lacks MOVE, reported, never `\Deleted`), `email flag
  --set/--clear` (`\Seen`, `\Flagged`, `\Answered`, keywords), `email
  trash` (MOVE to `\Trash`) and `email draft-create` (APPEND to `\Drafts`
  with `\Draft`, built by `build_draft`). All are dry runs unless
  `--apply`. MCP: `notification_email_move|trash|flag|draft_create`.
- `WriteGuardedIMAP4_SSL` writes only inside a one-shot allowance naming
  folder, UIDs and destination. EXPUNGE, UID EXPUNGE, CLOSE, folder
  DELETE / RENAME / CREATE, sequence-number STORE / COPY / MOVE and any
  `\Deleted` are always refused. Each applied write appends a 0600 audit
  line (who, when, op, folder, uid, message-id, subject, result).
- Attachments: ZIP, DOCX, XLSX, PPTX (ZIP container) and DOC, XLS, PPT (OLE
  container) are accepted. The bytes must match the extension.
- Accounts under `notification.mail_reader` in config.yaml or
  `SCITEX_NOTIFICATION_MAIL_*`. The password comes from the environment
  (removed after it is read) or a `password_command`, whose output is
  never echoed.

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

## [Unreleased]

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
