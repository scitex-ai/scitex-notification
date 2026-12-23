#!/usr/bin/env python3
"""Documents in both directions, by PDF (contract-free) or FAX (external lines).

Outbound: :func:`send_document` checks the recipient, renders the exact A4
pages (cover sheet included), applies the profile's rate limit, sends
through the profile's backend and records the job and an audit line;
:func:`get_document_status` polls it. ``transport="pdf"`` mails the PDF or
drops it in a folder; ``transport="fax"`` uses an email-to-FAX gateway or a
provider API (:class:`SinchFaxAdapter`; add others with
:class:`FaxProviderAdapter`). Switching transport is configuration only.

Inbound: :func:`receive_documents` (and the per-channel ``receive_from_*``)
returns each received PDF/TIFF unchanged with its SHA-256, page count,
sender and time. Reading the pages (OCR) belongs to another package.
"""

from ._config import (
    BACKENDS_BY_TRANSPORT,
    TransportProfile,
    default_documents_dir,
    get_transport_profile,
)
from ._fax_backends import DryRunBackend, EmailGatewayFaxBackend, gateway_address
from ._http import (
    FAX_ADAPTERS,
    FaxProviderAdapter,
    HttpFaxBackend,
    InboundFax,
    SinchFaxAdapter,
)
from ._inbound import (
    receive_documents,
    receive_from_email,
    receive_from_folder,
    receive_from_mailbox,
    receive_from_webhook,
    sniff_document,
)
from ._numbers import FaxNumber, FaxNumberError, parse_fax_number
from ._pdf_backends import PdfDropBackend, PdfEmailBackend
from ._render import RenderedDocument, find_japanese_font, render_document
from ._send import (
    get_document_status,
    list_document_jobs,
    make_backend,
    send_document,
    send_fax,
)
from ._types import (
    DOCUMENT_STATUSES,
    TRANSPORTS,
    BaseDocumentBackend,
    CoverSheet,
    DocumentError,
    DocumentJob,
    ReceivedDocument,
)

__all__ = [
    "BACKENDS_BY_TRANSPORT",
    "BaseDocumentBackend",
    "CoverSheet",
    "DOCUMENT_STATUSES",
    "DocumentError",
    "DocumentJob",
    "DryRunBackend",
    "EmailGatewayFaxBackend",
    "FAX_ADAPTERS",
    "FaxNumber",
    "FaxNumberError",
    "FaxProviderAdapter",
    "HttpFaxBackend",
    "InboundFax",
    "PdfDropBackend",
    "PdfEmailBackend",
    "ReceivedDocument",
    "RenderedDocument",
    "SinchFaxAdapter",
    "TRANSPORTS",
    "TransportProfile",
    "default_documents_dir",
    "find_japanese_font",
    "gateway_address",
    "get_document_status",
    "get_transport_profile",
    "list_document_jobs",
    "make_backend",
    "parse_fax_number",
    "receive_documents",
    "receive_from_email",
    "receive_from_folder",
    "receive_from_mailbox",
    "receive_from_webhook",
    "render_document",
    "send_document",
    "send_fax",
    "sniff_document",
]

# EOF
