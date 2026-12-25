#!/usr/bin/env python3
"""The inbox-routing knob: which agent answers an unthreaded operator mail."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .._local_config import _read_yaml_section

SECTION = "inbox_routing"
KNOB_FILE = "inbox-routing.yaml"
AGENT_NAME = re.compile(r"[A-Za-z0-9._@:-]{1,128}")
MAX_WAIT_MINUTES = 7 * 24 * 60


class RoutingConfigError(ValueError):
    """The knob holds an entry that cannot be used; nothing is routed."""


@dataclass(frozen=True)
class RoutingConfig:
    """Resolved knob. ``agents`` maps an agent name to its keywords."""

    enabled: bool = False
    dispatcher: str = ""
    fallback_owner: str = ""
    claim_wait_minutes: int = 30
    agents: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    claims_dir: str = ""
    name_prefixes: tuple[str, ...] = ()
    general_agents: tuple[str, ...] = ()

    @property
    def names(self) -> tuple[str, ...]:
        """Every agent a mail can be handed to, in the order written."""
        ordered = [*self.agents, self.dispatcher, self.fallback_owner]
        return tuple(dict.fromkeys(name for name in ordered if name))

    def known_name(self, name: str) -> str | None:
        """The knob's own spelling of ``name``, or ``None`` when it has no such agent.

        Case is ignored, and so is one of ``name_prefixes``: with ``bot-`` listed,
        ``bot-billing`` is the agent ``billing``. A name written in full wins.
        """
        names = {known.casefold(): known for known in self.names}
        given = (name or "").strip().casefold()
        if given in names:
            return names[given]
        for prefix in self.name_prefixes:
            if given.startswith(prefix.casefold()):
                known = names.get(given[len(prefix) :])
                if known:
                    return known
        return None

    def as_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "dispatcher": self.dispatcher,
            "fallback_owner": self.fallback_owner,
            "claim_wait_minutes": self.claim_wait_minutes,
            "agents": {name: list(words) for name, words in self.agents.items()},
            "claims_dir": self.claims_dir,
            "name_prefixes": list(self.name_prefixes),
            "general_agents": list(self.general_agents),
        }


def _agent(value: Any, key: str) -> str:
    name = str(value or "").strip()
    if name and not AGENT_NAME.fullmatch(name):
        raise RoutingConfigError(f"{key} is not an agent name: {name!r}")
    return name


def _keywords(value: Any, agent: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(w, str) for w in value):
        raise RoutingConfigError(f"agents.{agent} must be a list of keywords")
    words = tuple(word.strip() for word in value if word.strip())
    if any(len(word) < 2 for word in words):
        raise RoutingConfigError(f"agents.{agent}: a keyword needs 2+ characters")
    return words


def _prefixes(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(
        isinstance(p, str) and AGENT_NAME.fullmatch(p) for p in value
    ):
        raise RoutingConfigError(
            "name_prefixes must be a list of name beginnings, e.g. [bot-]"
        )
    return tuple(value)


def _general(value: Any, agents: Mapping) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or any(name not in agents for name in value):
        raise RoutingConfigError("general_agents must be a list of names from agents")
    return tuple(value)


def routing_config_paths(
    config_path: Path | str | None = None, environ: Mapping[str, str] | None = None
) -> list[Path]:
    """Config files in ascending precedence (knob file, user config, env, explicit)."""
    environ = os.environ if environ is None else environ
    base = environ.get("SCITEX_DIR")
    root = Path(base).expanduser() if base else Path("~").expanduser() / ".scitex"
    paths = [root / "notification" / KNOB_FILE, root / "notification" / "config.yaml"]
    if environ.get("SCITEX_NOTIFICATION_CONFIG"):
        paths.append(Path(environ["SCITEX_NOTIFICATION_CONFIG"]).expanduser())
    if config_path:
        paths.append(Path(config_path).expanduser())
    return paths


def default_claims_dir(environ: Mapping[str, str] | None = None) -> Path:
    environ = os.environ if environ is None else environ
    base = environ.get("SCITEX_DIR")
    root = Path(base).expanduser() if base else Path("~").expanduser() / ".scitex"
    return root / "notification" / "runtime" / "inbox-claims"


def load_routing_config(
    config_path: Path | str | None = None, environ: Mapping[str, str] | None = None
) -> RoutingConfig:
    """Resolve the knob; raises RoutingConfigError on an entry that cannot be used."""
    environ = os.environ if environ is None else environ
    merged: dict[str, Any] = {}
    for path in routing_config_paths(config_path, environ):
        merged.update(_read_yaml_section(path, SECTION))
    agents = merged.get("agents") or {}
    if not isinstance(agents, Mapping):
        raise RoutingConfigError("agents must map an agent name to its keywords")
    enabled = str(merged.get("enabled", False)).strip().lower() in ("1", "true", "yes")
    dispatcher = _agent(merged.get("dispatcher"), "dispatcher")
    if enabled and not dispatcher:
        raise RoutingConfigError("dispatcher is required when routing is enabled")
    try:
        wait = int(merged.get("claim_wait_minutes", 30))
    except (TypeError, ValueError):
        raise RoutingConfigError("claim_wait_minutes must be a whole number") from None
    if not 1 <= wait <= MAX_WAIT_MINUTES:
        raise RoutingConfigError(
            f"claim_wait_minutes must be between 1 and {MAX_WAIT_MINUTES}"
        )
    return RoutingConfig(
        enabled=enabled,
        dispatcher=dispatcher,
        fallback_owner=_agent(merged.get("fallback_owner"), "fallback_owner")
        or dispatcher,
        claim_wait_minutes=wait,
        agents={
            _agent(name, "agents key"): _keywords(words, str(name))
            for name, words in agents.items()
        },
        claims_dir=str(merged.get("claims_dir") or default_claims_dir(environ)),
        name_prefixes=_prefixes(merged.get("name_prefixes")),
        general_agents=_general(merged.get("general_agents"), agents),
    )


# EOF
