#!/usr/bin/env python3
"""MCP tools for sending and receiving documents by PDF or FAX.

``document_send`` is a dry run unless the client passes ``dry_run: false``,
like ``notify``: an MCP client must ask explicitly for a real send.
"""

from __future__ import annotations

from typing import Optional

__all__ = ["DOCUMENT_HANDLERS", "document_tool_schemas"]

_TRANSPORT = {
    "type": "string",
    "enum": ["pdf", "fax"],
    "description": "pdf (contract-free: email or drop folder) or fax; default: the profile's",
}


def document_tool_schemas(types) -> list:
    return [
        types.Tool(
            name="document_send",
            description=(
                "Send documents (PDF/TIFF/PNG/JPEG paths) and/or text as one A4 "
                "document with a cover sheet, by `transport` pdf (email attachment "
                "or drop folder) or fax (email-to-FAX gateway or provider API). "
                "Validates the recipient (FAX: E.164 or Japanese domestic), renders "
                "the exact pages, applies the profile's rate limit and records the "
                "job with an audit line. `dry_run` defaults to true."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "to": {
                        "type": "string",
                        "description": "FAX number, email or drop label",
                    },
                    "files": {"type": "array", "items": {"type": "string"}},
                    "text": {"type": "string"},
                    "transport": _TRANSPORT,
                    "profile": {"type": "string"},
                    "cover": {
                        "description": "false for none, or {to_name, subject, message}",
                        "anyOf": [{"type": "boolean"}, {"type": "object"}],
                    },
                    "dry_run": {"type": "boolean", "default": True},
                },
            },
        ),
        types.Tool(
            name="document_get_status",
            description="Job record of a sent document; polls an unfinished provider FAX job.",
            inputSchema={
                "type": "object",
                "properties": {
                    "job_id": {"type": "string"},
                    "refresh": {"type": "boolean", "default": True},
                },
                "required": ["job_id"],
            },
        ),
        types.Tool(
            name="document_list_jobs",
            description="Recent document jobs (pdf and fax), newest first.",
            inputSchema={
                "type": "object",
                "properties": {"limit": {"type": "integer", "default": 20}},
            },
        ),
        types.Tool(
            name="document_receive",
            description=(
                "Ingest received documents from a drop folder, a Maildir/mbox or an "
                ".eml file (fax-to-email). Returns each PDF/TIFF's sha256, pages, "
                "sender and time, unchanged and kept in the store. No OCR."
            ),
            inputSchema={
                "type": "object",
                "properties": {"source": {"type": "string"}, "transport": _TRANSPORT},
                "required": ["source"],
            },
        ),
        types.Tool(
            name="document_check_fax_number",
            description="Validate a FAX number (E.164 or Japanese domestic) and normalise it.",
            inputSchema={
                "type": "object",
                "properties": {"number": {"type": "string"}},
                "required": ["number"],
            },
        ),
    ]


def _error(exc: Exception) -> dict:
    return {"success": False, "error": f"{type(exc).__name__}: {exc}"}


async def document_send_handler(
    to: Optional[str] = None,
    files: Optional[list] = None,
    text: Optional[str] = None,
    transport: Optional[str] = None,
    profile: Optional[str] = None,
    cover=None,
    dry_run: bool = True,
) -> dict:
    from .._documents import send_document

    try:
        job = send_document(
            to, files or [], text=text, transport=transport, profile=profile,
            cover=cover, backend="dry-run" if dry_run else None,
        )  # fmt: skip
    except (ValueError, RuntimeError, OSError) as exc:
        return _error(exc)
    return {"success": job["status"] not in ("failed", "suppressed"), "job": job}


async def document_get_status_handler(job_id: str, refresh: bool = True) -> dict:
    from .._documents import get_document_status

    try:
        return {"success": True, "job": get_document_status(job_id, refresh=refresh)}
    except (ValueError, RuntimeError, OSError) as exc:
        return _error(exc)


async def document_list_jobs_handler(limit: int = 20) -> dict:
    from .._documents import list_document_jobs

    return {"success": True, "jobs": list_document_jobs(int(limit))}


async def document_receive_handler(
    source: str, transport: Optional[str] = None
) -> dict:
    from .._documents import receive_documents

    try:
        found = receive_documents(source, transport=transport or "pdf")
    except (ValueError, RuntimeError, OSError) as exc:
        return _error(exc)
    return {"success": True, "documents": [d.to_dict() for d in found]}


async def document_check_fax_number_handler(number: str) -> dict:
    from .._documents import FaxNumberError, parse_fax_number

    try:
        parsed = parse_fax_number(number)
    except FaxNumberError as exc:
        return _error(exc)
    return {"success": True, "e164": parsed.e164, "country_code": parsed.country_code}


DOCUMENT_HANDLERS = {
    "document_send": document_send_handler,
    "document_get_status": document_get_status_handler,
    "document_list_jobs": document_list_jobs_handler,
    "document_receive": document_receive_handler,
    "document_check_fax_number": document_check_fax_number_handler,
}

# EOF
