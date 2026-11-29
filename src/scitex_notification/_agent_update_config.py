#!/usr/bin/env python3
"""Local-file configuration for the agent-update interfaces.

Follows the SciTeX local-state layout: project scope
``<project>/.scitex/notification/config.yaml`` overrides user scope
``$SCITEX_DIR/notification/config.yaml`` (default ``~/.scitex/...``), and
``SCITEX_NOTIFICATION_CONFIG`` or an explicit path overrides both. No
directory is created by a read; the user config is lazily created on write
elsewhere in the ecosystem.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

#: Keys live under ``notification.agent_update`` in config.yaml.
SECTION = "agent_update"
#: Environment overrides use the SciTeX namespace (§6a).
ENV_PREFIX = "SCITEX_NOTIFICATION_AGENT_UPDATE_"


@dataclass(frozen=True)
class AgentUpdateConfig:
    """Resolved agent-update defaults; explicit API/CLI arguments still win."""

    agent: str | None = None
    host: str | None = None
    refs: list[str] = field(default_factory=list)
    send_script: Path | None = None
    event_prefix: str = "agent-update"
    dry_run: bool = True


def user_config_root() -> Path:
    """User-scope root, honouring ``SCITEX_DIR`` (§6)."""
    base = os.environ.get("SCITEX_DIR")
    root = Path(base).expanduser() if base else Path("~").expanduser() / ".scitex"
    return root / "notification"


def project_config_root(project_root: Path | str | None = None) -> Path:
    """Project-scope root; defaults to the current working directory."""
    root = Path(project_root) if project_root else Path.cwd()
    return root / ".scitex" / "notification"


def config_candidates(
    config_path: Path | str | None = None,
    *,
    project_root: Path | str | None = None,
) -> list[Path]:
    """Paths in ascending precedence (user, project, env, explicit)."""
    paths = [
        user_config_root() / "config.yaml",
        project_config_root(project_root) / "config.yaml",
    ]
    env_path = os.environ.get("SCITEX_NOTIFICATION_CONFIG")
    if env_path:
        paths.append(Path(env_path).expanduser())
    if config_path:
        paths.append(Path(config_path).expanduser())
    return paths


def _read_yaml(path: Path) -> Mapping[str, Any]:
    """Read one config file; missing/unreadable files contribute nothing."""
    if not path.is_file():
        return {}
    try:
        import yaml
    except ImportError:
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}
    if not isinstance(data, Mapping):
        return {}
    section = data.get("notification") or {}
    if not isinstance(section, Mapping):
        return {}
    value = section.get(SECTION) or {}
    return value if isinstance(value, Mapping) else {}


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def load_agent_update_config(
    config_path: Path | str | None = None,
    *,
    project_root: Path | str | None = None,
) -> AgentUpdateConfig:
    """Merge local config files and env overrides into one defaults object."""
    merged: dict[str, Any] = {}
    for path in config_candidates(config_path, project_root=project_root):
        merged.update(_read_yaml(path))

    agent = os.environ.get(ENV_PREFIX + "AGENT") or merged.get("agent")
    host = os.environ.get(ENV_PREFIX + "HOST") or merged.get("host")
    script = os.environ.get(ENV_PREFIX + "SEND_SCRIPT") or merged.get("send_script")
    prefix = os.environ.get(ENV_PREFIX + "EVENT_PREFIX") or merged.get("event_prefix")
    refs = merged.get("refs") or []
    if isinstance(refs, str):
        refs = [refs]
    dry_run = _env_bool(ENV_PREFIX + "DRY_RUN", bool(merged.get("dry_run", True)))
    default_script = user_config_root() / "skills" / "ywatanabe-email-notify" / "scripts" / "send.sh"
    return AgentUpdateConfig(
        agent=str(agent) if agent else None,
        host=str(host) if host else None,
        refs=[str(item) for item in refs],
        send_script=Path(script).expanduser() if script else default_script,
        event_prefix=str(prefix) if prefix else "agent-update",
        dry_run=dry_run,
    )

# EOF
