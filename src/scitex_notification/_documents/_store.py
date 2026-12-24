#!/usr/bin/env python3
"""Job records (one JSON file per job), rendered PDFs and the audit log.

Layout under the documents directory (see :func:`default_documents_dir`),
all 0600/0700::

    jobs/<job_id>.json     latest state of an outbound job (polling reads it)
    outbox/<job_id>.pdf    the exact pages that were rendered for the job
    inbox/<sha256>.<ext>   received documents, unchanged, named by their hash
    audit.jsonl            one line per job or receive event, append-only
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Union

from ._config import default_documents_dir
from ._types import DocumentError, DocumentJob

__all__ = ["DocumentStore", "new_job_id", "utc_now"]

_JOB_ID = re.compile(r"^(fax|pdf)-\d{8}T\d{6}Z-[0-9a-f]{8}$")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_job_id(transport: str = "fax") -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{transport}-{stamp}-{secrets.token_hex(4)}"


def _write_private(path: Path, data: bytes) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
    os.replace(temp, path)


class DocumentStore:
    """Job records, outbox PDFs, received documents and the audit log."""

    def __init__(self, root: Optional[Union[str, Path]] = None):
        self.root = Path(root).expanduser() if root else default_documents_dir()

    def _dir(self, name: str) -> Path:
        path = self.root / name
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        return path

    @property
    def audit_path(self) -> Path:
        return self.root / "audit.jsonl"

    def save_pdf(self, job_id: str, pdf: bytes) -> Path:
        path = self._dir("outbox") / f"{job_id}.pdf"
        _write_private(path, pdf)
        return path

    def save(self, job: DocumentJob, event: str) -> DocumentJob:
        """Write the job record and append one audit line for ``event``."""
        job.updated = utc_now()
        _write_private(
            self._dir("jobs") / f"{job.job_id}.json",
            json.dumps(job.to_dict(), ensure_ascii=False, indent=2).encode(),
        )
        self.audit(event, job)
        return job

    def save_received(self, data: bytes, sha256: str, suffix: str) -> Path:
        """Keep a received document as ``inbox/<sha256><suffix>`` (idempotent)."""
        path = self._dir("inbox") / f"{sha256}{suffix}"
        if not path.exists():
            _write_private(path, data)
        return path

    def audit(self, event: str, job) -> None:
        """Append one line; ``job`` is a :class:`DocumentJob` or a dict."""
        record = job if isinstance(job, dict) else job.to_dict()
        entry = {
            "ts": utc_now(),
            "event": event,
            **{k: v for k, v in record.items() if k not in ("detail", "metadata")},
        }
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.audit_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
            fcntl.flock(stream, fcntl.LOCK_UN)

    def load(self, job_id: str) -> DocumentJob:
        if not _JOB_ID.match(job_id or ""):
            raise DocumentError(f"not a document job id: {job_id!r}")
        path = self.root / "jobs" / f"{job_id}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise DocumentError(f"no document job {job_id} in {self.root}") from None
        return DocumentJob(**data)

    def list(self, limit: int = 20) -> list[DocumentJob]:
        folder = self.root / "jobs"
        if not folder.is_dir():
            return []
        paths = sorted(
            folder.glob("*-*.json"), key=lambda p: p.name.split("-", 1)[1], reverse=True
        )[: max(0, limit)]
        return [DocumentJob(**json.loads(p.read_text(encoding="utf-8"))) for p in paths]


# EOF
