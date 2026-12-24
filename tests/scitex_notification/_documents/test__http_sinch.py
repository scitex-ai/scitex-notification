"""HTTP backend + Sinch adapter against a local stub of the Sinch Fax v3 API.

The stub is a real HTTP server on 127.0.0.1 that answers the documented
endpoints (``POST /v3/projects/{id}/faxes``, ``GET .../faxes/{faxId}``) and
records each request. No network, no account, nothing is faxed.
"""

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from scitex_notification._documents import (
    DocumentError,
    HttpFaxBackend,
    SinchFaxAdapter,
    TransportProfile,
    get_document_status,
    receive_from_webhook,
    send_fax,
)

SETTINGS = {"project_id": "proj-1", "key_id": "kid", "key_secret": "local-test-only"}


@pytest.fixture
def sinch():
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _answer(self, body):
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            length = int(self.headers["Content-Length"])
            calls.append(
                ("POST", self.path, dict(self.headers), self.rfile.read(length))
            )
            self._answer({"id": "01FAX", "status": "QUEUED", "to": "+81312345678"})

        def do_GET(self):
            calls.append(("GET", self.path, dict(self.headers), b""))
            if self.path.endswith("/01FAX"):
                self._answer({"id": "01FAX", "status": "COMPLETED", "numberOfPages": 2})
            else:
                self.send_error(404)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    profile = TransportProfile(
        name="sinch-test", transport="fax", backend="http", provider_name="sinch",
        sender_number="+81312340000", provider={**SETTINGS, "base_url": base},
    )  # fmt: skip
    yield profile, calls
    server.shutdown()


def _backend(profile):
    return HttpFaxBackend(SinchFaxAdapter(profile.provider), sender="+81312340000")


def test_send_posts_to_the_project_faxes_endpoint(sinch, tmp_path):
    # Arrange
    profile, calls = sinch
    # Act
    send_fax("03-1234-5678", text="hi", profile=profile, backend=_backend(profile),
             store_dir=tmp_path / "s", rate_limit_dir=tmp_path / "r")  # fmt: skip
    # Assert
    assert [(c[0], c[1]) for c in calls] == [("POST", "/v3/projects/proj-1/faxes")]


def test_send_uses_basic_auth(sinch, tmp_path):
    # Arrange
    profile, calls = sinch
    send_fax("03-1234-5678", text="hi", profile=profile, backend=_backend(profile),
             store_dir=tmp_path / "s", rate_limit_dir=tmp_path / "r")  # fmt: skip
    # Act
    token = calls[0][2]["Authorization"].split()[1]
    # Assert
    assert base64.b64decode(token) == b"kid:local-test-only"


def test_send_uploads_the_pdf_as_multipart_file(sinch, tmp_path):
    # Arrange
    profile, calls = sinch
    job = send_fax("03-1234-5678", text="hi", profile=profile,
                   backend=_backend(profile), store_dir=tmp_path / "s",
                   rate_limit_dir=tmp_path / "r")  # fmt: skip
    # Act
    body = calls[0][3]
    # Assert
    assert open(job["pdf_path"], "rb").read() in body


def test_send_records_the_provider_id_and_queued_state(sinch, tmp_path):
    # Arrange
    profile, _ = sinch
    # Act
    job = send_fax("03-1234-5678", text="hi", profile=profile,
                   backend=_backend(profile), store_dir=tmp_path / "s",
                   rate_limit_dir=tmp_path / "r")  # fmt: skip
    # Assert
    assert (job["provider_id"], job["status"]) == ("01FAX", "queued")


def test_status_polls_and_saves_completed(sinch, tmp_path):
    # Arrange
    profile, _ = sinch
    job = send_fax("03-1234-5678", text="hi", profile=profile,
                   backend=_backend(profile), store_dir=tmp_path / "s",
                   rate_limit_dir=tmp_path / "r")  # fmt: skip
    # Act
    status = get_document_status(job["job_id"], store_dir=tmp_path / "s",
                                 backend=_backend(profile))  # fmt: skip
    # Assert
    assert status["status"] == "completed"


def test_adapter_refuses_plain_http_to_a_remote_host():
    # Arrange
    settings = {**SETTINGS, "base_url": "http://fax.example.org"}
    # Act
    ctx = pytest.raises(DocumentError, match="https")
    # Assert
    with ctx:
        SinchFaxAdapter(settings)


def test_adapter_needs_the_secret():
    # Arrange
    settings = {"project_id": "p", "key_id": "k"}
    # Act
    ctx = pytest.raises(DocumentError, match="key_secret")
    # Assert
    with ctx:
        SinchFaxAdapter(settings)


def test_json_incoming_fax_webhook_is_received(tmp_path):
    # Arrange
    pdf = b"%PDF-1.4\n1 0 obj << /Type /Page >> endobj\n%%EOF\n"
    body = json.dumps({
        "event": "INCOMING_FAX", "eventTime": "2026-12-15T01:00:00Z",
        "fax": {"id": "01IN", "from": "+81612345678", "to": "+81312340000",
                "numberOfPages": 1, "createTime": "2026-12-15T00:59:00Z"},
        "file": base64.b64encode(pdf).decode(), "fileType": "PDF",
    }).encode()  # fmt: skip
    # Act
    got = receive_from_webhook(body, "application/json", provider="sinch",
                               store_dir=tmp_path)  # fmt: skip
    # Assert
    assert (got.sender, got.pages, got.channel, got.transport) == (
        "+81612345678", 1, "webhook", "fax")  # fmt: skip


def test_multipart_incoming_fax_webhook_is_received(tmp_path):
    # Arrange
    pdf = b"%PDF-1.4\n1 0 obj << /Type /Page >> endobj\n%%EOF\n"
    fax = json.dumps({"id": "01IN", "from": "+81612345678"})
    b = "XyZ"
    body = (
        (
            f'--{b}\r\nContent-Disposition: form-data; name="event"\r\n\r\nINCOMING_FAX\r\n'
            f'--{b}\r\nContent-Disposition: form-data; name="fax"\r\n'
            f"Content-Type: application/json\r\n\r\n{fax}\r\n"
            f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="f.pdf"\r\n'
            f"Content-Type: application/pdf\r\n\r\n"
        ).encode()
        + pdf
        + f"\r\n--{b}--\r\n".encode()
    )
    # Act
    got = receive_from_webhook(body, f"multipart/form-data; boundary={b}",
                               provider="sinch", store_dir=tmp_path)  # fmt: skip
    # Assert
    assert (got.sender, got.data) == ("+81612345678", pdf)


def test_webhook_for_another_event_is_refused(tmp_path):
    # Arrange
    body = json.dumps({"event": "FAX_COMPLETED", "file": ""}).encode()
    # Act
    ctx = pytest.raises(DocumentError, match="not an incoming fax")
    # Assert
    with ctx:
        receive_from_webhook(body, "application/json", provider="sinch",
                             store_dir=tmp_path)  # fmt: skip
