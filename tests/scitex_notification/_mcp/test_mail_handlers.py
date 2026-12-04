"""MCP parity for the read-only mailbox tools."""

from __future__ import annotations

import asyncio

import pytest

from scitex_notification._mail_reader._service import OPERATIONS, WRITE_OPERATIONS
from scitex_notification._mcp.mail_handlers import (
    MAIL_TOOL_OPERATIONS,
    _python_kwargs,
    mail_tool_handler,
)


def test_every_mail_tool_maps_to_a_service_operation():
    # Arrange
    tools = MAIL_TOOL_OPERATIONS
    # Act
    missing = [op for op in tools.values() if op not in OPERATIONS and op not in WRITE_OPERATIONS]
    # Assert
    assert missing == []


def test_mcp_argument_names_map_to_python_names():
    # Arrange
    arguments = {
        "from": ["aist.go.jp"],
        "limit": 5,
        "no_counts": True,
        "subject": ["x"],
    }
    # Act
    kwargs = _python_kwargs(arguments)
    # Assert
    assert kwargs == {
        "from_": ["aist.go.jp"],
        "limit_per_folder": 5,
        "counts": False,
        "subject": ["x"],
    }


def test_unknown_mail_tool_returns_an_error_envelope():
    # Arrange
    name = "notification_email_delete_everything"
    # Act
    result = asyncio.run(mail_tool_handler(name, {}))
    # Assert
    assert result["success"] is False


def test_mail_tool_schemas_are_listed():
    # Arrange
    types = pytest.importorskip("mcp.types")
    from scitex_notification._mcp.mail_tool_schemas import mail_tool_schemas

    # Act
    names = {tool.name for tool in mail_tool_schemas(types)}
    # Assert
    assert names == set(MAIL_TOOL_OPERATIONS)
