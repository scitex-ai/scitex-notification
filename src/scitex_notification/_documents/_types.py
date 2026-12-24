#!/usr/bin/env python3
"""Document jobs, the cover sheet, received documents and the backend interface.

A *transport* is how a document travels: ``pdf`` (contract-free: email
attachment or a drop folder) or ``fax`` (an external FAX line through an
email gateway or a provider API; fees and a contract). Both share one
send/receive interface, so an app switches transport by configuration.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Optional

__all__ = [
    "DOCUMENT_STATUSES",
    "TRANSPORTS",
    "BaseDocumentBackend",
    "CoverSheet",
    "DocumentError",
    "DocumentJob",
    "ReceivedDocument",
    "Submission",
]

TRANSPORTS = ("pdf", "fax")

#: Normalised job states, whatever the backend reports.
#: ``dry_run``: rendered and recorded, nothing sent. ``submitted``: handed to
#: SMTP or a drop folder (no delivery receipt by API). ``queued`` /
#: ``in_progress`` / ``completed`` / ``failed``: provider state.
#: ``suppressed``: refused by the rate limit, nothing sent.
DOCUMENT_STATUSES = (
    "dry_run",
    "submitted",
    "queued",
    "in_progress",
    "completed",
    "failed",
    "suppressed",
)


class DocumentError(RuntimeError):
    """A document could not be prepared, sent, received or looked up."""


@dataclass(frozen=True)
class CoverSheet:
    """Cover sheet fields. Empty fields are left out of the sheet."""

    to_name: str = ""
    from_name: str = ""
    from_number: str = ""
    from_email: str = ""
    subject: str = ""
    message: str = ""

    @classmethod
    def coerce(cls, value) -> Optional["CoverSheet"]:
        """``None``/``True`` -> default sheet, ``False`` -> none, dict -> fields."""
        if value is False:
            return None
        if value is None or value is True:
            return cls()
        if isinstance(value, cls):
            return value
        if isinstance(value, dict):
            unknown = set(value) - set(cls.__dataclass_fields__)
            if unknown:
                raise DocumentError(
                    f"unknown cover fields: {', '.join(sorted(unknown))}"
                )
            return cls(**{k: str(v) for k, v in value.items() if v is not None})
        raise DocumentError("cover must be a dict, a CoverSheet, True or False")


@dataclass(frozen=True)
class Submission:
    """What a backend returns: its own id for the job and the state."""

    status: str
    provider_id: Optional[str] = None
    detail: dict = field(default_factory=dict)


@dataclass
class DocumentJob:
    """One outbound job, as recorded in the job store and the audit log."""

    job_id: str
    transport: str
    backend: str
    profile: str
    to: str  # E.164 for fax; address or drop label for pdf
    status: str
    pages: int
    document_sha256: str
    created: str
    updated: str
    provider_id: Optional[str] = None
    pdf_path: Optional[str] = None
    error: Optional[str] = None
    detail: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class ReceivedDocument:
    """One received document (FAX or PDF), identified by its SHA-256.

    ``data`` is the original bytes, unchanged; ``sha256`` is their hash.
    ``sender`` is the sender's FAX number (E.164) or email address when the
    channel reports one, else empty. ``path`` is where the store kept it.
    """

    transport: str
    channel: str  # email | drop | webhook | mailbox
    filename: str
    media_type: str
    sha256: str
    bytes: int
    pages: Optional[int]
    sender: str
    received_at: str
    data: bytes = field(repr=False, compare=False)
    path: Optional[str] = None
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        out = asdict(self)
        out.pop("data")
        return out


class BaseDocumentBackend(ABC):
    """A way to deliver a rendered PDF.

    The PDF passed to :meth:`submit` is already the exact page set (cover
    included), so every backend sends the same pages the dry run shows.
    """

    name: str = "base"

    @abstractmethod
    def submit(self, to, pdf: bytes, *, job_id: str, pages: int = 0) -> Submission:
        """Deliver ``pdf`` to ``to``; raise on failure (never return silently)."""

    def poll(self, provider_id: Optional[str]) -> Optional[Submission]:
        """Current provider state, or None when the backend cannot be polled."""
        return None


# EOF
