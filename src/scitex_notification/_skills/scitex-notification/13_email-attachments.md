---
description: |
  [TOPIC] Email Attachments
  [DETAILS] Images shown inline via Content-ID, PDFs attached (0.6.0+); type, size, count and filename checks before any SMTP; --attach on the CLI and attachments on MCP.
tags: [scitex-notification-email-attachments]
---

# Email attachments

`send_email(..., attachments=[...])` and `send_with_profile(..., attachments=[...])`
take file paths or `Attachment` objects (`make_attachment(name, data)`).

```python
import scitex_notification as stxn

stxn.send_with_profile(
    "operator", subject, body,
    html_body=stxn.render_message_html("notice", subject, body),
    attachments=["fig1.png", "report.pdf"],
    dry_run=True,  # checks the files and reports name/type/size; never connects
)
```

## Layout

- PNG, JPEG and WebP images are shown **inline** in the HTML part, referenced
  by `Content-ID` (`multipart/related`), so phone mail apps (iPhone Mail,
  Gmail) display them in the message. Images the HTML does not already
  reference by `cid:` are appended before `</body>`. Without an HTML part they
  become inline image parts of a `multipart/mixed` message.
- PDFs are ordinary attachments (`multipart/mixed`).
- The plain-text part is never changed.

## Checks

All run before any SMTP traffic (also on `dry_run`); every violation is
collected into one `AttachmentError` (a `ValueError`, `.violations` lists each).

| Rule | Limit |
|------|-------|
| Count | at most 8 files (`MAX_ATTACHMENTS`) |
| Size | 10 MiB each (`MAX_ATTACHMENT_BYTES`), 20 MiB total (`MAX_TOTAL_ATTACHMENT_BYTES`), no empty files |
| Type | PNG, JPEG, WebP, PDF only; the type sniffed from the bytes must match the extension (SVG, GIF, HTML, scripts refused) |
| Files | final symlinks are not followed; size is checked on the open descriptor before reading |
| Names | sanitised to letters/digits of any script plus `._-`, with the canonical extension; Japanese names are kept and sent RFC 2231-encoded (`filename*=utf-8''...`) in Content-Disposition and the Content-Type `name`; duplicates get `-2`, `-3` |
| Structure | `multipart/mixed` [ `multipart/alternative` [ text/plain, `multipart/related` [ text/html, inline images ] ], PDFs as `Content-Disposition: attachment` ]; files are never nested inside alternative/related (Thunderbird hides them there) |

`check_attachments(items)` applies all of this and returns the checked list;
`load_attachment(path)` and `make_attachment(name, data)` check one file.

## CLI and MCP

```bash
scitex-notification send-email -p operator -t notice --data-file n.json \
    --attach fig1.png --attach report.pdf --dry-run
scitex-notification send-agent-update --title "figures ready" --done "fig 1" \
    --event-id w1:figs:1 --attach fig1.png --dry-run
```

`send-agent-update` (and `deliver_agent_notice(attachments=...)`, MCP
`notification_send_agent_update(attachments=[...])`) checks the files, then
forwards absolute paths to the installed operator client as `--attach PATH`;
that client applies its own path policy (where files may be read from).
