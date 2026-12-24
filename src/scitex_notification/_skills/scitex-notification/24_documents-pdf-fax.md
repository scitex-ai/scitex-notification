---
description: |
  [TOPIC] Documents: send and receive by PDF or FAX
  [DETAILS] send_document / receive_documents with transport pdf (email attachment or drop folder, no contract) or fax (email-to-FAX gateway or provider API, Sinch adapter). Number validation (E.164, Japanese domestic), exact A4 page rendering with cover sheet, rate limit, job store and audit log, status polling; inbound PDF/TIFF with sha256, pages, sender, time. Configured in .scitex/notification; secrets never in config files. No OCR here.
tags: [scitex-notification-documents-pdf-fax]
---

# Documents: PDF and FAX, one interface

Many offices still run on FAX. `send_document` / `receive_documents` give an
app one interface for documents; `transport="pdf"` (default, contract-free)
mails a PDF or drops it in a folder, `transport="fax"` reaches FAX machines.
Switching is a config change, not a code change. Reading the pages (OCR) is
not done here: compose with an OCR package such as `scitex_cv` (see below).

## Send

```python
import scitex_notification as stxn

job = stxn.send_document(
    "03-1234-5678",                 # FAX: E.164 or Japanese domestic; pdf: email or drop label
    ["order.pdf"],                  # PDF/TIFF/PNG/JPEG
    text="ご注文ありがとうございます。",   # optional text pages (Japanese OK)
    cover={"to_name": "山田商店 御中", "subject": "発送のご案内"},  # False: no cover
    transport="fax",                # or "pdf"; omitted: the profile decides
)
job["job_id"], job["status"], job["pages"], job["pdf_path"], job["document_sha256"]
stxn.get_document_status(job["job_id"])   # polls a provider job until final
```

Every job: recipient validated first -> exact A4 pages rendered (FAX:
200 dpi pure black/white, >= 10.5 pt Japanese font, cover sheet with
sender/recipient/pages/date) and kept in the outbox -> rate limit
(`rate_max` per `rate_window_s`, else `suppressed`) -> backend -> job record
+ one audit line per event (`audit.jsonl`). Failures are recorded and raised.

| transport | backend | what it does |
|---|---|---|
| both | `dry-run` | render + record, send nothing (the unconfigured default) |
| pdf | `email` | PDF attached, over the verified-STARTTLS SMTP path |
| pdf | `drop` | `<job_id>.pdf` + `.json` note into a folder (atomic rename) |
| fax | `email-gateway` | mail to `<number>@<gateway_domain>` (internet FAX); stays `submitted` |
| fax | `http` | provider API via an adapter (`sinch`); status polled |

## Receive

```python
docs = stxn.receive_documents("~/fax-inbox", transport="fax")  # drop folder
docs = stxn.receive_documents("message.eml")                    # fax-to-email mail
# also: receive_from_mailbox(Maildir/mbox or imaplib client, folder=...),
#       receive_from_webhook(body, content_type, provider="sinch")
d = docs[0]; d.sha256, d.pages, d.sender, d.received_at, d.path
```

The bytes are kept unchanged as `inbox/<sha256>.<ext>` and audited, so a
later reading can name the exact original. Mail is read with `BODY.PEEK[]`
(no flags change).

## Configure (`{~,project}/.scitex/notification/config.yaml`)

```yaml
notification:
  documents:
    profile: office                 # default profile
    default_profiles: {fax: office-fax}
    profiles:
      office: {transport: pdf, backend: email, smtp_profile: ops}
      office-fax:
        transport: fax
        backend: http               # or email-gateway + gateway_domain + number_format
        provider: sinch
        sender_number: "+81312345678"
        provider_settings:
          project_id: "..."
          key_id: "..."
          key_secret_file: ~/.scitex/notification/secrets/sinch.key   # chmod 600
```

Env overrides: `SCITEX_NOTIFICATION_DOCUMENT_<NAME>_<KEY>`,
`..._<NAME>_PROVIDER_<KEY>`, `SCITEX_NOTIFICATION_DOCUMENT_PROFILE`. Secrets
(`*secret|password|token|key`) are refused in config files: use the env,
`<key>_file` (0600) or `<key>_gpg`. `smtp_profile` names an email profile
(`SCITEX_NOTIFICATION_PROFILE_<NAME>_*`, see 09). Store:
`$SCITEX_NOTIFICATION_DOCUMENTS_DIR` or `~/.scitex/notification/runtime/documents`.

## FAX provider: Sinch Fax API v3 (formerly Phaxio)

Chosen because the PDF is uploaded directly (`multipart/form-data` `file`,
no public URL), the OpenAPI docs give exact enums (`QUEUED`, `IN_PROGRESS`,
`COMPLETED`, `FAILURE`), and inbound FAX arrives as an `INCOMING_FAX`
webhook or fax-to-email. Twilio Programmable Fax is discontinued.

- Sign up: Sinch Build Dashboard (dashboard.sinch.com); a project gives
  `project_id`, an access key gives `key_id` + `key_secret`. Trial accounts
  send only to verified numbers until upgraded.
- Cost: flat USD 0.045 per page, pay as you go (sinch.com/apis/fax-api).
  Number rental price is not on the public pages.
- Japan (+81): not stated in the public docs; confirm outbound coverage and
  Japanese inbound numbers with Sinch before relying on it.
- Add another provider: subclass `FaxProviderAdapter` (`send_request`,
  `parse_send`, `status_request`, `parse_status`, `parse_incoming`) and
  register it in `FAX_ADAPTERS`.

## Compose with OCR (no dependency between the packages)

```python
import scitex_notification as stxn
import scitex_cv

for d in stxn.receive_documents("~/fax-inbox", transport="fax"):
    reading = scitex_cv.read_form(d.path, template="order-form.json")
    assert reading["source"]["sha256"] == d.sha256   # same original
    for field in reading["review"]:                  # low confidence: a person checks
        ...
```

## CLI / MCP

```bash
scitex-notification document send 03-1234-5678 order.pdf --transport fax          # dry run unless --yes
scitex-notification document send desk@example.org --text "請求書" --profile office --yes
scitex-notification document receive ~/fax-inbox --transport fax
scitex-notification document show-status <job_id>
scitex-notification document list-jobs
scitex-notification document show-profile --transport fax
scitex-notification document check-number 03-1234-5678
```

MCP: `document_send` (dry run unless `dry_run: false`), `document_get_status`,
`document_list_jobs`, `document_receive`, `document_check_fax_number`.
