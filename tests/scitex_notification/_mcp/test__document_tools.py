"""MCP document tools: schemas registered, handlers dry-run by default."""

import pytest

pytest.importorskip("PIL")

from scitex_notification._mcp._document_tools import (  # noqa: E402
    DOCUMENT_HANDLERS,
    document_check_fax_number_handler,
    document_send_handler,
)


@pytest.fixture
def isolated(tmp_path):
    import os

    keys = ("SCITEX_NOTIFICATION_DOCUMENTS_DIR", "SCITEX_NOTIFICATION_RATE_LIMIT_DIR",
            "SCITEX_NOTIFICATION_CONFIG")  # fmt: skip
    saved = {k: os.environ.get(k) for k in keys}
    os.environ["SCITEX_NOTIFICATION_DOCUMENTS_DIR"] = str(tmp_path / "store")
    os.environ["SCITEX_NOTIFICATION_RATE_LIMIT_DIR"] = str(tmp_path / "rate")
    os.environ["SCITEX_NOTIFICATION_CONFIG"] = str(tmp_path / "none.yaml")
    yield tmp_path
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def test_every_document_tool_has_a_schema():
    # Arrange
    types = pytest.importorskip("mcp.types")
    from scitex_notification._mcp._document_tools import document_tool_schemas

    # Act
    names = {tool.name for tool in document_tool_schemas(types)}
    # Assert
    assert names == set(DOCUMENT_HANDLERS)


async def test_send_is_a_dry_run_by_default(isolated):
    # Arrange
    args = {"to": "03-1234-5678", "text": "hello", "transport": "fax"}
    # Act
    out = await document_send_handler(**args)
    # Assert
    assert out["job"]["status"] == "dry_run"


async def test_bad_number_is_reported_not_raised():
    # Arrange
    number = "12"
    # Act
    out = await document_check_fax_number_handler(number)
    # Assert
    assert out["success"] is False
