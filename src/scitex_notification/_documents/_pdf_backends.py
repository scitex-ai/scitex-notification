#!/usr/bin/env python3
"""The contract-free ``pdf`` transport: email attachment or a drop folder.

``email`` mails the PDF to an address over the package's SMTP path (the
recipient is the ``to`` of the job). ``drop`` writes ``<job_id>.pdf`` and a
``<job_id>.json`` note (recipient, pages, sha256) into a folder that another
system, a shared drive or a scanner/printer workflow picks up.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
from pathlib import Path
from typing import Optional

from .._profiles import Profile
from ._config import TransportProfile
from ._fax_backends import mail_pdf
from ._types import BaseDocumentBackend, DocumentError, Submission

__all__ = ["PdfDropBackend", "PdfEmailBackend", "check_email_address"]

_ADDRESS = re.compile(r"^[^@\s,<>\"']+@[^@\s,<>\"']+\.[^@\s,<>\"']+$")


def check_email_address(text: str) -> str:
    """The address itself, or :class:`DocumentError` for anything else."""
    value = (text or "").strip()
    if not _ADDRESS.match(value):
        raise DocumentError(f"{text!r} is not a single email address")
    return value


class PdfEmailBackend(BaseDocumentBackend):
    """Mail the rendered PDF to the recipient's address."""

    name = "email"

    def __init__(
        self,
        profile: TransportProfile,
        smtp: Optional[Profile] = None,
        ssl_context: Optional[ssl.SSLContext] = None,
    ):
        self.profile = profile
        self.smtp = smtp
        self.ssl_context = ssl_context

    def submit(self, to, pdf: bytes, *, job_id: str, pages: int = 0) -> Submission:
        address = check_email_address(str(to))
        values = {"job_id": job_id, "pages": pages, "number": "",
                  "transport": "PDF"}  # fmt: skip
        detail = mail_pdf(
            address, pdf, profile=self.profile, values=values, smtp=self.smtp,
            ssl_context=self.ssl_context,
        )  # fmt: skip
        return Submission(status="submitted", detail=detail)


class PdfDropBackend(BaseDocumentBackend):
    """Write the PDF and a JSON note into the profile's drop folder."""

    name = "drop"

    def __init__(self, profile: TransportProfile):
        if not profile.drop_dir:
            raise DocumentError(f"profile {profile.name!r} has no drop_dir")
        self.folder = Path(profile.drop_dir).expanduser()

    def submit(self, to, pdf: bytes, *, job_id: str, pages: int = 0) -> Submission:
        self.folder.mkdir(parents=True, exist_ok=True)
        target = self.folder / f"{job_id}.pdf"
        if target.exists():
            raise DocumentError(f"{target} already exists")
        note = {
            "job_id": job_id,
            "to": str(to),
            "pages": pages,
            "sha256": hashlib.sha256(pdf).hexdigest(),
        }
        # Write under a hidden temporary name, then rename: a watcher of the
        # folder never sees a half-written PDF.
        temp = self.folder / f".{job_id}.pdf.part"
        temp.write_bytes(pdf)
        (self.folder / f"{job_id}.json").write_text(
            json.dumps(note, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(temp, target)
        return Submission(status="submitted", detail={"path": str(target)})


# EOF
