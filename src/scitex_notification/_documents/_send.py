#!/usr/bin/env python3
"""Send a document by PDF or FAX and poll its status, through one interface.

Every job, whatever the transport and backend, goes through the same steps:

1. the recipient is checked first (FAX: :func:`parse_fax_number`; pdf by
   email: one address);
2. the exact pages are rendered (cover sheet + text + documents) and kept
   in the outbox, so what was sent can always be shown again; FAX pages are
   pure black-and-white, PDF pages keep their grey;
3. the profile's rate limit (``rate_max`` jobs per ``rate_window_s``) is
   checked; a refused job is recorded as ``suppressed`` and nothing is sent;
4. the backend submits the PDF; a failure is recorded as ``failed`` and the
   error is raised (fail loud);
5. the job record is written and one audit line is appended per event.

``transport="pdf"`` (default) needs no contract; ``transport="fax"`` reaches
FAX machines. Switching is configuration only (see :mod:`._config`).
"""

from __future__ import annotations

import ssl
from pathlib import Path
from typing import Optional, Sequence, Union

from .._rate_limit import RateLimiter
from ._config import TransportProfile, get_transport_profile
from ._fax_backends import DryRunBackend, EmailGatewayFaxBackend
from ._http import HttpFaxBackend, get_adapter
from ._numbers import parse_fax_number
from ._pdf_backends import PdfDropBackend, PdfEmailBackend, check_email_address
from ._render import render_document
from ._store import DocumentStore, new_job_id, utc_now
from ._types import BaseDocumentBackend, CoverSheet, DocumentError, DocumentJob

__all__ = [
    "get_document_status",
    "list_document_jobs",
    "make_backend",
    "send_document",
    "send_fax",
]

_FINAL = ("dry_run", "completed", "failed", "suppressed")


def make_backend(
    profile: TransportProfile,
    backend: Optional[str] = None,
    ssl_context: Optional[ssl.SSLContext] = None,
) -> BaseDocumentBackend:
    """The backend ``profile`` configures, or ``backend`` to override it."""
    name = backend or profile.backend
    if name == "dry-run":
        return DryRunBackend()
    if profile.transport == "pdf" and name == "email":
        return PdfEmailBackend(profile, ssl_context=ssl_context)
    if profile.transport == "pdf" and name == "drop":
        return PdfDropBackend(profile)
    if profile.transport == "fax" and name == "email-gateway":
        return EmailGatewayFaxBackend(profile, ssl_context=ssl_context)
    if profile.transport == "fax" and name == "http":
        sender = (
            parse_fax_number(profile.sender_number).e164
            if profile.sender_number
            else ""
        )
        return HttpFaxBackend(
            get_adapter(profile.provider_name, profile.provider),
            sender=sender,
            ssl_context=ssl_context,
        )
    raise DocumentError(f"backend {name!r} is not a {profile.transport} backend")


def _recipient(to: str, profile: TransportProfile, backend: BaseDocumentBackend):
    if profile.transport == "fax":
        return parse_fax_number(to)
    if isinstance(backend, PdfEmailBackend):
        return check_email_address(to)
    if not to or not str(to).strip() or any(c in str(to) for c in "\r\n"):
        raise DocumentError("recipient must be a non-empty single line")
    return str(to).strip()


def send_document(
    to: Optional[str],
    documents: Sequence[Union[str, Path]] = (),
    *,
    text: Optional[str] = None,
    cover: Union[dict, CoverSheet, bool, None] = None,
    transport: Optional[str] = None,
    profile: Union[str, TransportProfile, None] = None,
    backend: Union[str, BaseDocumentBackend, None] = None,
    store_dir: Optional[Union[str, Path]] = None,
    rate_limit_dir: Optional[Union[str, Path]] = None,
    font_pt: float = 12.0,
    ssl_context: Optional[ssl.SSLContext] = None,
) -> dict:
    """Send ``documents`` (PDF/TIFF/PNG/JPEG paths) and/or ``text``.

    ``to``: a FAX number (fax), an email address (pdf by email) or a label
    (pdf drop folder); ``None`` uses the profile's ``to``. ``transport``:
    ``"pdf"`` or ``"fax"``; omitted, the profile decides. ``profile``: a
    configured profile name (default: the configured default for the
    transport, else a dry run). ``backend``: overrides the profile's
    backend (e.g. ``"dry-run"``) or is a backend instance. ``cover``:
    ``None``/``True`` for a cover sheet from the profile, a dict of
    :class:`CoverSheet` fields, or ``False`` for none.

    Returns the job record as a dict. Raises :class:`FaxNumberError` or
    :class:`DocumentError` for a bad recipient, and :class:`DocumentError`
    when rendering or sending fails (the failed job is still recorded).
    """
    resolved = (
        profile
        if isinstance(profile, TransportProfile)
        else get_transport_profile(profile, transport=transport)
    )
    if transport is not None and resolved.transport != transport:
        raise DocumentError(f"profile {resolved.name!r} is not a {transport} profile")
    engine = (
        backend
        if isinstance(backend, BaseDocumentBackend)
        else make_backend(resolved, backend, ssl_context)
    )
    recipient = _recipient(to or resolved.to, resolved, engine)
    sheet = CoverSheet.coerce(cover)
    if sheet is not None:
        sheet = CoverSheet(
            to_name=sheet.to_name,
            from_name=sheet.from_name or resolved.sender_name,
            from_number=sheet.from_number or resolved.sender_number,
            from_email=sheet.from_email or resolved.sender_email,
            subject=sheet.subject,
            message=sheet.message,
        )
    job_id = new_job_id(resolved.transport)
    rendered = render_document(
        recipient, documents, text=text, cover=sheet, job_id=job_id,
        font_pt=font_pt, bilevel=resolved.transport == "fax",
    )  # fmt: skip
    store = DocumentStore(store_dir)
    now = utc_now()
    job = DocumentJob(
        job_id=job_id,
        transport=resolved.transport,
        backend=engine.name,
        profile=resolved.name,
        to=getattr(recipient, "e164", recipient),
        status="rendered",
        pages=rendered.pages,
        document_sha256=rendered.sha256,
        created=now,
        updated=now,
        pdf_path=str(store.save_pdf(job_id, rendered.pdf)),
    )
    store.save(job, "rendered")
    limiter = RateLimiter(
        resolved.rate_window_s, rate_limit_dir, max_events=resolved.rate_max
    )
    with limiter.hold(f"{resolved.transport}:{resolved.name}") as allowed:
        if not allowed:
            job.status = "suppressed"
            job.error = (
                f"rate limit: at most {resolved.rate_max} {resolved.transport} jobs "
                f"per {resolved.rate_window_s:g}s for profile {resolved.name!r}"
            )
            return store.save(job, "suppressed").to_dict()
        try:
            submission = engine.submit(
                recipient, rendered.pdf, job_id=job_id, pages=rendered.pages
            )
        except Exception as exc:
            job.status, job.error = "failed", f"{type(exc).__name__}: {exc}"
            store.save(job, "failed")
            if isinstance(exc, DocumentError):
                raise
            raise DocumentError(f"{job_id} was not sent: {exc}") from exc
    job.status = submission.status
    job.provider_id = submission.provider_id
    job.detail = submission.detail
    event = "dry_run" if job.status == "dry_run" else "submitted"
    return store.save(job, event).to_dict()


def send_fax(
    to_number: str, documents: Sequence[Union[str, Path]] = (), **kwargs
) -> dict:
    """:func:`send_document` with ``transport="fax"``."""
    return send_document(to_number, documents, transport="fax", **kwargs)


def get_document_status(
    job_id: str,
    *,
    refresh: bool = True,
    store_dir: Optional[Union[str, Path]] = None,
    backend: Optional[BaseDocumentBackend] = None,
) -> dict:
    """The job record; with ``refresh`` an unfinished provider job is polled.

    Email, gateway and drop jobs stay ``submitted``: they have no delivery
    API. A changed state is saved and audited (event ``status``).
    """
    store = DocumentStore(store_dir)
    job = store.load(job_id)
    if not refresh or job.status in _FINAL or not job.provider_id:
        return job.to_dict()
    engine = backend or make_backend(
        get_transport_profile(job.profile, transport=job.transport), job.backend
    )
    update = engine.poll(job.provider_id)
    if update is not None and (update.status, update.detail) != (
        job.status,
        job.detail,
    ):
        job.status, job.detail = update.status, update.detail
        store.save(job, "status")
    return job.to_dict()


def list_document_jobs(
    limit: int = 20, *, store_dir: Optional[Union[str, Path]] = None
) -> list[dict]:
    """The most recent jobs of both transports, newest first."""
    return [job.to_dict() for job in DocumentStore(store_dir).list(limit)]


# EOF
