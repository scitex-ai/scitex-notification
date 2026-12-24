#!/usr/bin/env python3
"""Receive documents (FAX or PDF) from mail, a mailbox, a drop folder or a webhook.

Every channel returns the same :class:`ReceivedDocument`: the original bytes
unchanged, their SHA-256, the media type sniffed from the bytes, the page
count, the sender (FAX number in E.164 when the channel reports one, else
the email address) and the time received. Documents are kept in the store
as ``inbox/<sha256>.<ext>`` and each receipt is one audit line, so a later
reading (e.g. OCR in another package) can name the exact original it used.

Nothing here reads the content: turning pages into text is the job of an
OCR package (for example ``scitex_cv``), composed by the application.
"""

from __future__ import annotations

import email
import email.policy
import email.utils
import hashlib
import io
import json
import mailbox as _mailbox
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Union

from ._http import get_adapter
from ._numbers import FaxNumberError, parse_fax_number
from ._store import DocumentStore, utc_now
from ._types import TRANSPORTS, DocumentError, ReceivedDocument

__all__ = [
    "receive_documents",
    "receive_from_email",
    "receive_from_folder",
    "receive_from_mailbox",
    "receive_from_webhook",
    "sniff_document",
]

_MAGIC = {b"%PDF-": "application/pdf", b"II*\x00": "image/tiff",
          b"MM\x00*": "image/tiff"}  # fmt: skip
_SUFFIX = {"application/pdf": ".pdf", "image/tiff": ".tif"}
_PDF_PAGE = re.compile(rb"/Type\s*/Page(?![a-zA-Z])")


def sniff_document(data: bytes) -> Optional[str]:
    """``application/pdf`` or ``image/tiff`` from the bytes, else None."""
    return next((m for magic, m in _MAGIC.items() if data.startswith(magic)), None)


def _pages(data: bytes, media: str) -> Optional[int]:
    if media == "application/pdf":
        return len(_PDF_PAGE.findall(data)) or None
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        with Image.open(io.BytesIO(data)) as image:
            return getattr(image, "n_frames", 1)
    except (OSError, ValueError):
        return None


def _sender_from_address(address: str) -> str:
    """A gateway mail's ``0312345678@gw`` sender becomes ``+81312345678``."""
    local = address.split("@", 1)[0]
    if re.fullmatch(r"\+?[\d\-]{8,20}", local):
        try:
            return parse_fax_number(local).e164
        except FaxNumberError:
            pass
    return address


def _make(data, *, transport, channel, filename, sender, received_at, metadata,
          store: Optional[DocumentStore]) -> ReceivedDocument:  # fmt: skip
    if transport not in TRANSPORTS:
        raise DocumentError(f"transport must be one of {', '.join(TRANSPORTS)}")
    media = sniff_document(data)
    if media is None:
        raise DocumentError(f"{filename or 'document'}: not a PDF or TIFF document")
    sha = hashlib.sha256(data).hexdigest()
    path = str(store.save_received(data, sha, _SUFFIX[media])) if store else None
    document = ReceivedDocument(
        transport=transport, channel=channel, filename=filename, media_type=media,
        sha256=sha, bytes=len(data), pages=_pages(data, media), sender=sender,
        received_at=received_at, data=data, path=path, metadata=metadata,
    )  # fmt: skip
    if store:
        store.audit("received", document.to_dict())
    return document


def _store(store: bool, store_dir) -> Optional[DocumentStore]:
    return DocumentStore(store_dir) if store else None


def receive_from_email(
    message, *, transport: str = "pdf", store: bool = True, store_dir=None
) -> list[ReceivedDocument]:
    """Every PDF/TIFF document attached to one mail (fax-to-email or plain).

    ``message``: an :class:`email.message.Message`, raw bytes or an ``.eml``
    path. The type is taken from the bytes, never from the MIME header.
    """
    if isinstance(message, (str, Path)):
        message = Path(message).read_bytes()
    if isinstance(message, bytes):
        message = email.message_from_bytes(message, policy=email.policy.default)
    addresses = email.utils.getaddresses([str(message.get("From", ""))])
    address = addresses[0][1] if addresses else ""
    try:
        when = email.utils.parsedate_to_datetime(str(message.get("Date")))
        received = when.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError):
        received = utc_now()
    meta = {"from_address": address, "subject": str(message.get("Subject", "")),
            "message_id": str(message.get("Message-ID", ""))}  # fmt: skip
    found = []
    for part in message.walk():
        if part.is_multipart():
            continue
        payload = part.get_payload(decode=True) or b""
        if sniff_document(payload):
            found.append(_make(
                payload, transport=transport, channel="email",
                filename=part.get_filename() or "", received_at=received,
                sender=_sender_from_address(address) if address else "",
                metadata=meta, store=_store(store, store_dir),
            ))  # fmt: skip
    return found


def receive_from_mailbox(
    source, *, folder: Optional[str] = None, since: Optional[str] = None,
    transport: str = "pdf", store: bool = True, store_dir=None,
) -> list[ReceivedDocument]:  # fmt: skip
    """Documents from every mail in a mailbox folder, read-only.

    ``source``: a local Maildir or mbox path, or a connected ``imaplib``
    client (``folder`` is then selected read-only and fetched with
    ``BODY.PEEK[]``, so no flag changes). ``since`` (``YYYY-MM-DD``) limits
    IMAP to mail on or after that day.
    """
    raw: list[bytes] = []
    if isinstance(source, (str, Path)):
        path = Path(source).expanduser()
        box = _mailbox.Maildir(path, create=False) if path.is_dir() else (
            _mailbox.mbox(path, create=False))  # fmt: skip
        if folder:
            box = box.get_folder(folder)
        raw = [m.as_bytes() for m in box]
    else:
        status, _ = source.select(folder or "INBOX", readonly=True)
        if status != "OK":
            raise DocumentError(f"cannot select mailbox folder {folder!r}")
        criteria = ["ALL"]
        if since:
            day = datetime.strptime(since, "%Y-%m-%d").strftime("%d-%b-%Y")
            criteria = ["SINCE", day]
        status, data = source.search(None, *criteria)
        for number in (data[0] or b"").split():
            status, parts = source.fetch(number, "(BODY.PEEK[])")
            raw += [p[1] for p in parts if isinstance(p, tuple)]
    found = []
    for item in raw:
        found += receive_from_email(
            item, transport=transport, store=store, store_dir=store_dir
        )
    return found


def receive_from_folder(
    folder, *, transport: str = "pdf", processed_dir=None, store: bool = True,
    store_dir=None,
) -> list[ReceivedDocument]:  # fmt: skip
    """PDF/TIFF files in a drop folder (hidden and ``.part`` files skipped).

    A ``<name>.json`` next to a file may give ``sender`` (or ``from``).
    ``processed_dir``: move each ingested file (and its note) there, so the
    next call does not return it again.
    """
    root = Path(folder).expanduser()
    if not root.is_dir():
        raise DocumentError(f"drop folder not found: {root}")
    found = []
    for path in sorted(root.iterdir()):
        if path.name.startswith(".") or path.suffix.lower() not in (
            ".pdf",
            ".tif",
            ".tiff",
        ):
            continue
        note_path = path.with_suffix(".json")
        note = {}
        if note_path.is_file():
            try:
                note = json.loads(note_path.read_text(encoding="utf-8"))
            except ValueError:
                note = {}
        sender = str(note.get("sender") or note.get("from") or "")
        mtime = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        found.append(_make(
            path.read_bytes(), transport=transport, channel="drop",
            filename=path.name, sender=_sender_from_address(sender) if sender else "",
            received_at=mtime.isoformat(timespec="seconds"),
            metadata={"folder": str(root), "note": note},
            store=_store(store, store_dir),
        ))  # fmt: skip
        if processed_dir:
            target = Path(processed_dir).expanduser()
            target.mkdir(parents=True, exist_ok=True)
            os.replace(path, target / path.name)
            if note_path.is_file():
                os.replace(note_path, target / note_path.name)
    return found


def receive_from_webhook(
    body: bytes, content_type: str, *, provider: str, settings: Optional[dict] = None,
    store: bool = True, store_dir=None,
) -> ReceivedDocument:  # fmt: skip
    """A provider's inbound-FAX webhook (e.g. Sinch ``INCOMING_FAX``).

    ``settings`` are the provider settings; parsing needs no credential, so
    placeholders are used when they are not given.
    """
    adapter_settings = settings or {"project_id": "-", "key_id": "-", "key_secret": "-"}
    inbound = get_adapter(provider, adapter_settings).parse_incoming(body, content_type)
    sender = str(inbound.metadata.get("from") or "")
    return _make(
        inbound.data, transport="fax", channel="webhook",
        filename=f"{inbound.metadata.get('id') or 'fax'}{_SUFFIX.get(inbound.media_type, '')}",
        sender=_sender_from_address(sender) if sender else "",
        received_at=str(inbound.metadata.get("createTime") or utc_now()),
        metadata={"provider": provider, **inbound.metadata},
        store=_store(store, store_dir),
    )  # fmt: skip


def receive_documents(
    source: Union[str, Path], *, transport: str = "pdf", **kwargs
) -> list[ReceivedDocument]:
    """Dispatch on ``source``: a Maildir or mbox, an ``.eml`` file, or a drop folder."""
    path = Path(source).expanduser()
    if path.is_dir() and all((path / d).is_dir() for d in ("cur", "new", "tmp")):
        return receive_from_mailbox(path, transport=transport, **kwargs)
    if path.is_dir():
        return receive_from_folder(path, transport=transport, **kwargs)
    if path.suffix.lower() == ".eml":
        return receive_from_email(path, transport=transport, **kwargs)
    if path.suffix.lower() in (".mbox", ".mbx"):
        return receive_from_mailbox(path, transport=transport, **kwargs)
    raise DocumentError(f"{path}: give a drop folder, a Maildir/mbox or an .eml file")


# EOF
