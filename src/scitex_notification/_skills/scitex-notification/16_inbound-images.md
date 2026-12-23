---
description: |
  [TOPIC] Images in Received Mail
  [DETAILS] Find every image a received message carries (attachments, inline, cid, octet-stream, HEIC, remote https) by content, with size/count limits and a guarded remote fetcher.
tags: [scitex-notification-inbound-images]
---

# Images in received mail

Mail apps pack a picture in different ways, and a reader that only looks at
attachments misses most of them. `extract_message_images` finds all of them:

| How it arrives | Typical sender | `origin` |
|---|---|---|
| `Content-Disposition: attachment` | any | `attachment` |
| inline part in `multipart/related`, shown by `<img src="cid:...">` | iPhone Mail, Apple Mail, Gmail | `cid` |
| image part with `inline` or no disposition | Thunderbird, Outlook | `inline` |
| `application/octet-stream` named `*.png`/`*.jpg`/... | some webmail | by disposition |
| HEIC/HEIF photo | iPhone camera | converted to PNG with the `heic` extra |
| remote `<img src="https://...">`; plain text says "View image" | a picture pasted from a web page | `remote` |

```python
import email, email.policy
import scitex_notification as stxn

message = email.message_from_bytes(raw, policy=email.policy.default)
images, skipped = stxn.extract_message_images(
    message, fetch_remote=stxn.fetch_remote_image  # only for messages you trust
)
for image in images:
    image.content_type, image.filename, image.origin, image.data
```

- The type always comes from the bytes (PNG, JPEG, GIF, WebP, HEIC, HEIF);
  SVG, PDF and anything else is skipped with a reason.
- At most 15 MiB per image and 8 images per message, for every kind; the
  same picture referenced twice is returned once.
- Without `fetch_remote`, remote pictures are listed in `skipped` with their
  host. `fetch_remote_image` fetches https on port 443 from public addresses
  only (checked before each connection and every redirect), without cookies
  or credentials, size-capped, and refuses non-image content.
- `pip install scitex-notification[heic]` adds `pillow-heif`; HEIC/HEIF is
  then converted to PNG (`converted_from="image/heic"`), otherwise kept.

Nothing is written or opened here; the caller decides trust and where files go.
