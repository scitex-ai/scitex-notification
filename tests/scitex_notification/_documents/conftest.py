"""Shared fixtures: private store/rate-limit dirs and ready-made profiles."""

import pytest

pytest.importorskip("PIL")

from scitex_notification._documents import TransportProfile  # noqa: E402


@pytest.fixture
def dirs(tmp_path):
    return {"store_dir": tmp_path / "store", "rate_limit_dir": tmp_path / "rate"}


@pytest.fixture
def fax_dry_run():
    return TransportProfile(
        name="test-fax", transport="fax", backend="dry-run",
        sender_name="Example Lab", sender_number="+81312345678",
    )  # fmt: skip


@pytest.fixture
def pdf_dry_run():
    return TransportProfile(name="test-pdf", transport="pdf", backend="dry-run")
