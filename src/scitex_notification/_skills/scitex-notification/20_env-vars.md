---
description: |
  [TOPIC] scitex-notification Environment Variables
  [DETAILS] SCITEX_NOTIFICATION_* env vars — default backend, env-file source, Twilio credentials, SMTP credentials, webhook URL, Telegram token.
tags: [scitex-notification-env-vars]
---

# Environment Variables

Read at import time and on demand by `scitex_notification`.

## Core routing

| Variable                                 | Purpose                                        |
|------------------------------------------|------------------------------------------------|
| `SCITEX_NOTIFICATION_DEFAULT_BACKEND`    | Backend tried first (e.g. `audio`, `email`)    |
| `SCITEX_NOTIFICATION_ENV_SRC`            | `.env`/`.src` file or directory loaded on import; replaces variables already set |
| `SCITEX_NOTIFICATION_CONFIG`             | Path to a YAML config file                     |

## Twilio (phone + SMS)

| Variable                              | Purpose                                  |
|---------------------------------------|------------------------------------------|
| `SCITEX_NOTIFICATION_TWILIO_SID`      | Twilio Account SID                       |
| `SCITEX_NOTIFICATION_TWILIO_TOKEN`    | Twilio Auth Token                        |
| `SCITEX_NOTIFICATION_TWILIO_FROM`     | Sending phone number (E.164)             |
| `SCITEX_NOTIFICATION_TWILIO_TO`       | Default destination number               |

## SMTP (email)

| Variable                              | Purpose                          |
|---------------------------------------|----------------------------------|
| `SCITEX_NOTIFICATION_EMAIL_FROM`      | `From:` address and SMTP login   |
| `SCITEX_NOTIFICATION_EMAIL_PASSWORD`  | SMTP password                    |
| `SCITEX_NOTIFICATION_EMAIL_TO`        | Recipient                        |
| `SCITEX_NOTIFICATION_EMAIL_SMTP_HOST` | Default `smtp.gmail.com`         |
| `SCITEX_NOTIFICATION_EMAIL_SMTP_PORT` | Default `587`                    |

## Webhook / Telegram

| Variable                                | Purpose                          |
|-----------------------------------------|----------------------------------|
| `SCITEX_NOTIFICATION_WEBHOOK_URL`       | HTTP POST destination            |
| `SCITEX_NOTIFICATION_TELEGRAM_TOKEN`    | Telegram bot token               |
| `SCITEX_NOTIFICATION_TELEGRAM_CHAT_ID`  | Telegram chat ID                 |
| `SCITEX_NOTIFICATION_TELEGRAM_POLLING_ENABLED` | `true`: `telegram-channel` also receives (default `false`) |

## Precedence

For the backends, highest first:

```
1. Explicit kwargs to alert / call / sms
2. Environment variables above
3. One YAML file: $SCITEX_NOTIFICATION_CONFIG, else ~/.scitex/notification/config.yaml
4. Built-in defaults
```

A project's `.scitex/notification/config.yaml` is not read for the backends; the
agent notices and the inbox watch do read it (`11_agent-update-sender.md`).

See `08_configuration.md` for the YAML schema and `05_backends.md` for
per-backend availability checks.


## Email profiles and rate-limit state

`SCITEX_NOTIFICATION_PROFILE_<NAME>_{FROM,FROM_NAME,TO,SMTP_HOST,SMTP_PORT,PASSWORD,PASSWORD_FILE,PASSWORD_GPG,PASSWORD_COMMAND,GNUPGHOME}`
define named sending identities; `SCITEX_NOTIFICATION_RATE_LIMIT_DIR` moves
the repeat-suppression state. See
[09_email-templates-profiles](09_email-templates-profiles.md).


## Calendar milestones

`SCITEX_NOTIFICATION_GCAL_ACCOUNT` (required: the account entries are written
as), `SCITEX_NOTIFICATION_GCAL_CLIENT_FILE` (Desktop OAuth client JSON, 0600)
and `SCITEX_NOTIFICATION_GCAL_TOKEN_FILE` (refresh token from `calendar
authorize`, 0600); both files default to `$SCITEX_DIR/notification/secrets/`.
See [10_calendar-milestones](10_calendar-milestones.md).


## Notice HTML part

`SCITEX_NOTIFICATION_LOCAL_LINK_SCHEME` (`scitex-open`, the default, or `file`)
selects the link scheme of drive-letter paths. See
[18_notice-file-links](18_notice-file-links.md).


## Notice filing

`SCITEX_NOTIFICATION_FILING_{USER,PASSWORD,IMAP_HOST,IMAP_PORT,IMAP_TLS,PARENT,SENDER,LOG}`
pin the mailbox, the parent folder and the sender for `notices
list-folders|move`; `notices rescue` also needs
`SCITEX_NOTIFICATION_FILING_{JUNK,AUTHSERV}`; `SCITEX_NOTIFICATION_NOTICE_FILING_{ENABLED,NEW_MAIL_ONLY,DEFAULT_FOLDER,BACKLOG_DAYS,MAX_MESSAGES}`
fill knob keys the YAML omits. See [21_notice-filing](21_notice-filing.md).


## Client mail

`SCITEX_NOTIFICATION_CLIENT_MAIL_{CONFIG,USER,PASSWORD,IMAP_HOST,IMAP_PORT,AUTHSERV,RESULT_PLACE,LOG}`
pin the setting file, the mailbox and its server for `client-mail
list|read|save-attachments`. See [26_client-mail](26_client-mail.md).
