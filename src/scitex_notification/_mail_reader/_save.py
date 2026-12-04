#!/usr/bin/env python3
"""Save a message's attachments into a private directory; never open or run them.

Files land in ``$SCITEX_DIR/notification/runtime/mail-attachments/<hash>/``
(``~/.scitex/...`` by default), where ``<hash>`` is the first 16 hex digits
of SHA-256 over the Message-ID (else folder, UIDVALIDITY and UID). The
directory is 0700 and each file 0600, created with ``O_EXCL | O_NOFOLLOW``.
Filenames come from the sender, so they are sanitised: no directories, no
control or bidi characters, no leading dots, bounded length.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import unicodedata
from pathlib import Path

from ._body import attachment_bytes, walk_message
from ._client import MailReadRefused
from ._read import load_message

MAX_NAME_BYTES = 180
_RESERVED = re.compile(r'[<>:"|?*\x00]')


def sanitize_filename(name, fallback: str = "attachment.bin") -> str:
    """A sender-supplied filename -> one safe path component."""
    text = unicodedata.normalize("NFC", str(name or ""))
    text = text.replace("\\", "/").split("/")[-1]
    text = "".join(ch for ch in text if unicodedata.category(ch)[0] != "C")
    text = _RESERVED.sub("_", text).strip().lstrip(".-").rstrip(". ")
    if not text or text in (".", ".."):
        text = fallback
    if len(text.encode("utf-8")) > MAX_NAME_BYTES:
        stem, dot, ext = text.rpartition(".")
        ext = (dot + ext) if dot and len(ext.encode()) <= 16 else ""
        stem = stem if ext else text
        budget = MAX_NAME_BYTES - len(ext.encode())
        stem = stem.encode("utf-8")[:budget].decode("utf-8", "ignore")
        text = stem + ext
    return text


def attachments_root() -> Path:
    base = os.environ.get("SCITEX_DIR")
    root = Path(base).expanduser() if base else Path.home() / ".scitex"
    return root / "notification" / "runtime" / "mail-attachments"


def message_key(message_id: str, folder: str, uidvalidity, uid) -> str:
    seed = (message_id or "").strip() or f"{folder}\0{uidvalidity}\0{uid}"
    return hashlib.sha256(seed.encode("utf-8", "replace")).hexdigest()[:16]


def private_dir(path: Path) -> Path:
    """Create ``path`` (and parents) 0700; refuse a symlink or foreign owner."""
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    info = os.lstat(path)
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise MailReadRefused(f"{path} is not a plain directory")
    if info.st_uid != os.getuid():
        raise MailReadRefused(f"{path} is owned by another user")
    os.chmod(path, 0o700)
    return path


def _write_new(path: Path, data: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fd = None
            fh.write(data)
    finally:
        if fd is not None:
            os.close(fd)


def store_attachment(directory: Path, name: str, data: bytes) -> Path:
    """Write ``data`` as ``name`` (0600); identical content is reused, else -2, -3 ..."""
    digest = hashlib.sha256(data).hexdigest()
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    for n in range(1, 1000):
        candidate = directory / (name if n == 1 else f"{stem}-{n}{dot}{ext}")
        if candidate.is_symlink():
            continue
        if candidate.exists():
            if hashlib.sha256(candidate.read_bytes()).hexdigest() == digest:
                return candidate
            continue
        _write_new(candidate, data)
        return candidate
    raise MailReadRefused(f"too many files named {name!r}")


def save_mail_attachments(
    client,
    folder=None,
    uid=None,
    message_id=None,
    indexes=None,
    root=None,
    dry_run: bool = False,
) -> dict:
    """Save a message's attachments (all, or those at ``indexes``); return their paths.

    The files are untrusted data: they are written only, never opened,
    executed or previewed by this function. With ``dry_run`` nothing is
    written; the planned (sanitised) names and directory are returned.
    """
    found, uidvalidity, uid, _raw, msg, _flags = load_message(
        client, folder, uid, message_id
    )
    _text, _source, attachments = walk_message(msg)
    wanted = set(int(i) for i in indexes) if indexes else None
    mid = str(msg.get("Message-ID", "") or "")
    base = Path(root) if root else attachments_root()
    directory = base / message_key(mid, found["name"], uidvalidity, uid)
    if not dry_run:
        private_dir(base)
        private_dir(directory)
    saved = []
    for index, (meta, part) in enumerate(attachments):
        if wanted is not None and index not in wanted:
            continue
        data = attachment_bytes(part)
        fallback = f"attachment-{index + 1}.bin"
        name = sanitize_filename(meta["filename"], fallback)
        path = directory / name if dry_run else store_attachment(directory, name, data)
        saved.append(
            {
                "index": index,
                "original_filename": meta["filename"],
                "filename": path.name,
                "content_type": meta["content_type"],
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "path": str(path),
            }
        )
    return {
        "folder": found["display"],
        "uid": uid,
        "message_id": mid.strip(),
        "directory": str(directory),
        "count": len(saved),
        "dry_run": bool(dry_run),
        "saved": saved,
        "seen_unchanged": True,
        "untrusted_content": True,
    }


# EOF
