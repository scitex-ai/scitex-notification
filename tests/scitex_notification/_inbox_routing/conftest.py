"""Shared knob for the inbox-routing tests."""

from __future__ import annotations

import datetime as dt

import pytest

from scitex_notification._inbox_routing import ClaimStore, RoutingConfig

RECEIVED = dt.datetime(2026, 12, 6, 12, 0, tzinfo=dt.timezone.utc)
KEY = "message-id:<mail-1@example.org>"


@pytest.fixture
def config(tmp_path):
    return RoutingConfig(
        enabled=True,
        dispatcher="affairs",
        fallback_owner="affairs",
        claim_wait_minutes=30,
        agents={
            "office": ("入札", "ACME", "官公需"),
            "paper-scitex-clew": ("clew", "manuscript"),
            "affairs": ("融資", "invoice"),
        },
        claims_dir=str(tmp_path / "claims"),
        name_prefixes=("bot-",),
    )


@pytest.fixture
def store(config):
    return ClaimStore(config.claims_dir)
