#!/usr/bin/env python3

"""Tests for the MCP notify handler's argument routing.

The `notify` tool schema declares send-level arguments (``idempotency_key``)
next to constructor-level ones. ``notify_handler`` receives them all as one flat
mapping and forwarded that whole mapping into BOTH the backend constructor and
``send()``. Every backend constructor is strict — ``WebhookBackend(url=None)``,
``TelegramBackend(bot_token, chat_id)`` — so any send-level argument raised
``TypeError`` inside construction and ``send()`` was never called: the
notification silently never happened and the caller got a generic failure with
no delivery receipt.

No mocks (repo no-mocks policy — STX-NM002 / audit rule PA-306): every case here
drives the real handler, the real backend registry and the real backend classes.
The fake Bot API transport is a hand-rolled callable injected through the
backend's documented ``transports`` seam, and the absent Telegram credentials the
config-error case needs come from a yield fixture that unsets the two env vars
and restores them, not from monkeypatch.
"""

from __future__ import annotations

import asyncio
import os

import pytest

from scitex_notification._backends import (
    BACKENDS,
    DesktopBackend,
    NotifyResult,
    WebhookBackend,
    get_backend,
)
from scitex_notification._backends._telegram import TelegramBackend
from scitex_notification._mcp.handlers import (
    _constructor_kwargs,
    notify_handler,
    render_message_handler,
    validate_message_handler,
)

_TELEGRAM_ENV_VARS = (
    "SCITEX_NOTIFICATION_TELEGRAM_TOKEN",
    "SCITEX_NOTIFICATION_TELEGRAM_CHAT_ID",
)


@pytest.fixture
def telegram_credentials_absent():
    """Run with Telegram credentials unset, restoring the exact env after."""
    saved = {name: os.environ.pop(name, None) for name in _TELEGRAM_ENV_VARS}
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is not None:
                os.environ[name] = value


class RecordingTransport:
    """Hand-rolled fake Bot API transport: records what it was asked to send."""

    def __init__(self):
        self.calls: list[tuple] = []

    def __call__(self, token, chat_id, text, caption=""):
        self.calls.append((token, chat_id, text))
        return {"ok": True, "result": {"message_id": 456}}


class TestConstructorKwargs:
    def test_keeps_only_the_keywords_the_constructor_accepts(self):
        # Arrange
        kwargs = {"url": "https://example.invalid/hook", "idempotency_key": "run-1"}

        # Act
        accepted = _constructor_kwargs(WebhookBackend, kwargs)

        # Assert
        assert accepted == {"url": "https://example.invalid/hook"}

    def test_drops_send_level_file_arguments(self):
        # Arrange
        kwargs = {"bot_token": "t", "chat_id": "1", "image_path": "x.png"}

        # Act
        accepted = _constructor_kwargs(TelegramBackend, kwargs)

        # Assert
        assert accepted == {"bot_token": "t", "chat_id": "1"}

    def test_drops_send_level_arguments_for_a_backend_without_its_own_init(self):
        # Arrange
        # Regression: DesktopBackend declares no __init__ of its own, so
        # inspecting __init__ resolved to object.__init__, whose **kwargs read
        # as "accepts anything". The key then leaked into
        # Backend(idempotency_key=...) -> "DesktopBackend() takes no arguments",
        # the same TypeError this seam exists to prevent, one inheritance level
        # down: send() was never reached and no receipt was produced.
        kwargs = {"idempotency_key": "run-1", "image_path": "x.png"}

        # Act
        accepted = _constructor_kwargs(DesktopBackend, kwargs)
        constructed = get_backend("desktop", **accepted)

        # Assert
        assert (accepted, type(constructed).__name__) == ({}, "DesktopBackend")

    def test_passes_everything_to_a_constructor_that_takes_kwargs(self):
        # Arrange
        class Liberal:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

        kwargs = {"idempotency_key": "run-1", "image_path": "x.png"}

        # Act
        accepted = _constructor_kwargs(Liberal, kwargs)

        # Assert
        assert accepted == kwargs


class TestNotifyHandlerArgumentRouting:
    @pytest.mark.asyncio
    async def test_idempotency_key_no_longer_breaks_backend_construction(self):
        # Arrange
        # Regression: this returned "WebhookBackend.__init__() got an unexpected
        # keyword argument 'idempotency_key'" and send() was never reached. An
        # empty url is a real config-error input, so the case needs no network.
        # Act
        out = await notify_handler(
            message="boundary probe", backend="webhook", url="", idempotency_key="run-1"
        )

        # Assert
        assert (out["results"][0]["success"], out["results"][0]["error"]) == (
            False,
            "No webhook URL configured",
        )

    @pytest.mark.asyncio
    async def test_idempotency_key_reaches_send_and_returns_in_the_receipt(
        self, telegram_credentials_absent
    ):
        # Arrange
        # Act
        out = await notify_handler(
            message="boundary probe", backend="telegram", idempotency_key="run-1"
        )

        # Assert
        assert (
            out["results"][0]["success"],
            out["results"][0]["error_code"],
            out["results"][0]["idempotency_key"],
        ) == (False, "configuration_error", "run-1")

    @pytest.mark.asyncio
    async def test_injected_transport_receipts_the_provider_message_id(self):
        # Arrange
        transport = RecordingTransport()

        # Act
        out = await notify_handler(
            message="boundary probe",
            backend="telegram",
            bot_token="test-token",
            chat_id="123",
            transports={"message": transport},
            idempotency_key="run-1",
        )

        # Assert
        entry = out["results"][0]
        assert (
            entry["success"],
            entry["delivery_id"],
            entry["idempotency_key"],
            transport.calls,
        ) == (True, "456", "run-1", [("test-token", "123", "boundary probe")])

    @pytest.mark.asyncio
    async def test_missing_idempotency_key_leaves_the_receipt_field_empty(self):
        # Arrange
        # Act
        out = await notify_handler(message="boundary probe", backend="webhook", url="")

        # Assert
        assert (
            out["results"][0]["success"],
            out["results"][0]["idempotency_key"],
        ) == (False, None)


if __name__ == "__main__":
    import os

    pytest.main([os.path.abspath(__file__), "-v"])

# EOF


# --- message template handlers ---------------------------------------------

MESSAGE_DATA = {
    "kind": "FYI",
    "title": "backup finished",
    "done": ["backup ok"],
    "meta": {"agent": "a1", "host": "h1"},
}


def test_render_message_handler_returns_subject():
    # Arrange
    data = MESSAGE_DATA
    # Act
    result = asyncio.run(render_message_handler(data))
    # Assert
    assert result["subject"] == "[SciTeX-a1] FYI: backup finished"


def test_render_message_handler_reports_violations():
    # Arrange
    data = {"kind": "FYI"}
    # Act
    result = asyncio.run(render_message_handler(data))
    # Assert
    assert result["success"] is False and result["violations"]


def test_validate_message_handler_accepts_a_rendered_notice():
    # Arrange
    rendered = asyncio.run(render_message_handler(MESSAGE_DATA))
    # Act
    result = asyncio.run(
        validate_message_handler(rendered["subject"], rendered["body"], agent="a1")
    )
    # Assert
    assert result == {"success": True, "template": "notice", "violations": []}


class _TimeoutProbe(DesktopBackend):
    """A real registered backend that records the send-level arguments."""

    name = "timeout_probe"
    seen: dict = {}

    async def send(self, message, title=None, level=None, **kwargs):
        type(self).seen = kwargs
        return NotifyResult(True, self.name, message, "now")


@pytest.fixture
def timeout_probe():
    BACKENDS[_TimeoutProbe.name] = _TimeoutProbe
    try:
        yield _TimeoutProbe
    finally:
        del BACKENDS[_TimeoutProbe.name]


def test_notify_without_timeout_leaves_the_configured_one(timeout_probe):
    # Arrange
    name = timeout_probe.name
    # Act
    asyncio.run(notify_handler("m", backend=name))
    # Assert
    assert "timeout" not in timeout_probe.seen


def test_notify_forwards_an_explicit_timeout(timeout_probe):
    # Arrange
    name = timeout_probe.name
    # Act
    asyncio.run(notify_handler("m", backend=name, timeout=2.0))
    # Assert
    assert timeout_probe.seen["timeout"] == 2.0
