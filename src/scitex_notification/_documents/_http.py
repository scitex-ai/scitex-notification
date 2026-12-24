#!/usr/bin/env python3
"""HTTP FAX API backend: a thin transport plus one adapter per provider.

An adapter turns "send this PDF to this number" and "what is job X now"
into HTTP requests and parses the answers; :class:`HttpFaxBackend` does the
transport (stdlib ``urllib``, TLS verified) and never knows the provider.
Add a provider by subclassing :class:`FaxProviderAdapter` and registering
it in :data:`FAX_ADAPTERS`.

Implemented: :class:`SinchFaxAdapter` for the Sinch Fax API v3 (formerly
Phaxio): ``POST /v3/projects/{projectId}/faxes`` with the PDF uploaded as
``multipart/form-data`` (no public URL needed), ``GET .../faxes/{id}`` for
status (``QUEUED``, ``IN_PROGRESS``, ``COMPLETED``, ``FAILURE``), HTTP Basic
auth with an access key id and secret, and the ``INCOMING_FAX`` webhook.
"""

from __future__ import annotations

import base64
import email.parser
import email.policy
import json
import secrets
import ssl
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Mapping, Optional

from ._numbers import FaxNumber
from ._types import BaseDocumentBackend, DocumentError, Submission

__all__ = [
    "FAX_ADAPTERS",
    "FaxProviderAdapter",
    "HttpFaxBackend",
    "HttpRequest",
    "InboundFax",
    "SinchFaxAdapter",
    "get_adapter",
]


@dataclass(frozen=True)
class HttpRequest:
    method: str
    url: str
    headers: dict = field(default_factory=dict)
    body: Optional[bytes] = field(default=None, repr=False)


@dataclass(frozen=True)
class InboundFax:
    """A received FAX document from a provider webhook."""

    data: bytes = field(repr=False)
    media_type: str
    metadata: dict = field(default_factory=dict)


class FaxProviderAdapter(ABC):
    """Provider-specific request building and response parsing."""

    name = "base"

    @abstractmethod
    def send_request(
        self, to: FaxNumber, pdf: bytes, filename: str, sender: str
    ) -> HttpRequest: ...

    @abstractmethod
    def parse_send(self, body: bytes) -> Submission: ...

    @abstractmethod
    def status_request(self, provider_id: str) -> HttpRequest: ...

    @abstractmethod
    def parse_status(self, body: bytes) -> Submission: ...

    def parse_incoming(self, body: bytes, content_type: str) -> InboundFax:
        raise DocumentError(f"{self.name}: inbound webhooks are not supported")


def _multipart(fields: Mapping[str, str], files: Mapping[str, tuple]) -> tuple:
    boundary = "scitex-fax-" + secrets.token_hex(12)
    out = bytearray()
    for key, value in fields.items():
        out += f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n'.encode()
        out += value.encode() + b"\r\n"
    for key, (filename, media_type, data) in files.items():
        out += (
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f'name="{key}"; filename="{filename}"\r\n'
            f"Content-Type: {media_type}\r\n\r\n"
        ).encode()
        out += data + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


def _json(body: bytes) -> dict:
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise DocumentError(f"provider answered with non-JSON ({exc})") from exc
    if not isinstance(data, dict):
        raise DocumentError("provider answered with an unexpected JSON value")
    return data


class SinchFaxAdapter(FaxProviderAdapter):
    """Sinch Fax API v3. Provider settings of the profile:

    ``project_id``, ``key_id``, ``key_secret`` (from the environment,
    ``key_secret_file`` or ``key_secret_gpg``; see :mod:`._config`),
    optional ``base_url`` (default ``https://fax.api.sinch.com``),
    ``service_id`` and ``callback_url``.
    """

    name = "sinch"
    _STATUS = {
        "QUEUED": "queued",
        "IN_PROGRESS": "in_progress",
        "COMPLETED": "completed",
        "FAILURE": "failed",
    }

    def __init__(self, settings: Mapping[str, str]):
        missing = [k for k in ("project_id", "key_id") if not settings.get(k)]
        secret = settings.get("key_secret")
        if not secret:
            missing.append("key_secret")
        if missing:
            raise DocumentError("sinch adapter needs provider settings: " + ", ".join(missing))  # fmt: skip
        self.base = settings.get("base_url", "https://fax.api.sinch.com").rstrip("/")
        if not self.base.startswith(
            ("https://", "http://127.0.0.1", "http://localhost")
        ):
            raise DocumentError(
                "PROVIDER_BASE_URL must be https:// (or local for tests)"
            )
        self.project = settings["project_id"]
        self.service_id = settings.get("service_id", "")
        self.callback_url = settings.get("callback_url", "")
        token = base64.b64encode(f"{settings['key_id']}:{secret}".encode()).decode()
        self._auth = {"Authorization": f"Basic {token}", "Accept": "application/json"}

    def _url(self, suffix: str = "") -> str:
        return f"{self.base}/v3/projects/{self.project}/faxes{suffix}"

    def send_request(self, to, pdf, filename, sender) -> HttpRequest:
        fields = {"to": to.e164}
        if sender:
            fields["from"] = sender
        if self.service_id:
            fields["serviceId"] = self.service_id
        if self.callback_url:
            fields["callbackUrl"] = self.callback_url
        body, content_type = _multipart(
            fields, {"file": (filename, "application/pdf", pdf)}
        )
        return HttpRequest(
            "POST", self._url(), {**self._auth, "Content-Type": content_type}, body
        )

    def _submission(self, data: dict) -> Submission:
        status = self._STATUS.get(str(data.get("status", "")).upper())
        if not data.get("id") or status is None:
            raise DocumentError(
                f"sinch: unexpected fax object (status={data.get('status')!r})"
            )
        keep = ("numberOfPages", "pagesSentSuccessfully", "errorType", "errorCode",
                "errorMessage", "price", "createTime", "completedTime")  # fmt: skip
        return Submission(
            status=status,
            provider_id=str(data["id"]),
            detail={k: data[k] for k in keep if k in data},
        )

    def parse_send(self, body: bytes) -> Submission:
        return self._submission(_json(body))

    def status_request(self, provider_id: str) -> HttpRequest:
        if not provider_id or "/" in provider_id:
            raise DocumentError("sinch: invalid fax id")
        return HttpRequest("GET", self._url("/" + provider_id), dict(self._auth))

    def parse_status(self, body: bytes) -> Submission:
        return self._submission(_json(body))

    def parse_incoming(self, body: bytes, content_type: str) -> InboundFax:
        """An ``INCOMING_FAX`` webhook (``application/json`` or multipart)."""
        if content_type.lower().startswith("application/json"):
            data = _json(body)
            try:
                document = base64.b64decode(data.get("file") or "", validate=True)
            except ValueError as exc:
                raise DocumentError("sinch webhook: file is not base64") from exc
            file_type = str(data.get("fileType") or "PDF").upper()
            fax = data.get("fax") or {}
        else:
            message = email.parser.BytesParser(policy=email.policy.default).parsebytes(
                f"Content-Type: {content_type}\r\n\r\n".encode() + body
            )
            parts = {p.get_param("name", header="content-disposition"): p
                     for p in message.iter_parts()}  # fmt: skip
            document = parts["file"].get_content() if "file" in parts else b""
            file_type = "PDF"
            fax = json.loads(parts["fax"].get_content()) if "fax" in parts else {}
            data = (
                {"event": parts["event"].get_content().strip('"\n ')}
                if "event" in parts
                else {}
            )
        if data.get("event") not in (None, "INCOMING_FAX"):
            raise DocumentError(
                f"sinch webhook: not an incoming fax ({data.get('event')})"
            )
        if not document:
            raise DocumentError("sinch webhook: no file in the payload")
        media = {"PDF": "application/pdf", "TIF": "image/tiff"}.get(file_type)
        if media is None:
            raise DocumentError(f"sinch webhook: unsupported fileType {file_type}")
        meta = {
            k: fax.get(k) for k in ("id", "from", "to", "numberOfPages", "createTime")
        }
        return InboundFax(data=document, media_type=media, metadata=meta)


FAX_ADAPTERS = {"sinch": SinchFaxAdapter}


def get_adapter(name: str, settings: Mapping[str, str]) -> FaxProviderAdapter:
    try:
        cls = FAX_ADAPTERS[name]
    except KeyError:
        raise DocumentError(
            f"unknown FAX provider {name!r}; available: {', '.join(FAX_ADAPTERS)}"
        ) from None
    return cls(settings)


class HttpFaxBackend(BaseDocumentBackend):
    """Sends through a provider adapter over HTTPS (certificate verified)."""

    name = "http"

    def __init__(
        self,
        adapter: FaxProviderAdapter,
        sender: str = "",
        timeout: float = 30.0,
        ssl_context: Optional[ssl.SSLContext] = None,
    ):
        self.adapter = adapter
        self.sender = sender
        self.timeout = timeout
        self.ssl_context = ssl_context or ssl.create_default_context()

    def _call(self, request: HttpRequest) -> bytes:
        req = urllib.request.Request(
            request.url, data=request.body, headers=request.headers,
            method=request.method,
        )  # fmt: skip
        context = self.ssl_context if request.url.startswith("https://") else None
        try:
            with urllib.request.urlopen(
                req, timeout=self.timeout, context=context
            ) as r:
                return r.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:300].decode("utf-8", "replace")
            raise DocumentError(
                f"{self.adapter.name}: HTTP {exc.code}: {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise DocumentError(f"{self.adapter.name}: {exc.reason}") from exc

    def submit(
        self, to: FaxNumber, pdf: bytes, *, job_id: str, pages: int = 0
    ) -> Submission:
        request = self.adapter.send_request(to, pdf, f"{job_id}.pdf", self.sender)
        return self.adapter.parse_send(self._call(request))

    def poll(self, provider_id: Optional[str]) -> Optional[Submission]:
        if not provider_id:
            return None
        return self.adapter.parse_status(
            self._call(self.adapter.status_request(provider_id))
        )


# EOF
