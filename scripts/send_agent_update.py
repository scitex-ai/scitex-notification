#!/usr/bin/env python3
"""Standalone entry point for the scitex-notification agent-update sender.

The implementation lives in ``scitex_notification._agent_update`` so the
Python API, CLI and MCP tool share one code path. Running this file from a
source checkout uses that checkout's ``src`` directory.
"""

from __future__ import annotations

import sys
from pathlib import Path

SOURCE_SRC = Path(__file__).resolve().parents[1] / "src"
if str(SOURCE_SRC) not in sys.path:
    sys.path.insert(0, str(SOURCE_SRC))

from scitex_notification._agent_update import (  # noqa: E402
    build_agent_notice,
    deliver_agent_notice,
    main,
)

__all__ = ["build_agent_notice", "deliver_agent_notice", "main"]

if __name__ == "__main__":
    sys.exit(main())

# EOF
