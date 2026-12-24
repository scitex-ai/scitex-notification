#!/usr/bin/env python3
"""The notice-filing knob: which agent's notices go to which folder.

Read from ``notification.notice_filing`` of, in ascending precedence:

1. ``$SCITEX_DIR/notification/notice-filing.yaml`` (default
   ``~/.scitex/notification/notice-filing.yaml``): the knob file, meant to
   be shared across hosts;
2. ``$SCITEX_DIR/notification/config.yaml``: host-private overrides;
3. ``$SCITEX_NOTIFICATION_CONFIG``; 4. an explicit path.

A later file replaces a key of an earlier one whole (``agents`` is not
merged entry by entry). Project scope is left out on purpose: one run
files every agent's notices, so the mapping must not depend on the
directory it was started from.

Scalars resolve as direct argument -> YAML -> environment -> default.
Nothing is filed unless ``enabled`` is true.
"""

from __future__ import annotations

import fnmatch
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from .._local_config import _read_yaml_section

#: Keys live under ``notification.notice_filing`` in config.yaml.
SECTION = "notice_filing"
ENV_PREFIX = "SCITEX_NOTIFICATION_NOTICE_FILING_"
#: The shared knob file, next to the host-private config.yaml.
KNOB_FILE = "notice-filing.yaml"
#: A folder value that means "leave the notice in INBOX".
KEEP_IN_INBOX = ""
#: A folder value that means "the filing parent itself".
PARENT_ITSELF = "/"
_KEEP_WORDS = frozenset({"", "inbox", "none", "null"})
_TRUE = frozenset({"1", "true", "yes", "on"})
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
MAX_MESSAGES_LIMIT = 500


class FilingConfigError(ValueError):
    """The knob cannot be used as written; nothing is filed."""


@dataclass(frozen=True)
class FilingRule:
    """``agent`` (glob) and ``subject`` (regular expression) both must match."""

    folder: str
    agent: str | None = None
    subject: str | None = None

    def matches(self, agent: str, subject: str) -> bool:
        if self.agent is not None and not fnmatch.fnmatchcase(agent, self.agent):
            return False
        if self.subject is not None and not re.search(self.subject, subject):
            return False
        return True


@dataclass(frozen=True)
class FilingConfig:
    """Resolved knob. ``default_folder`` ``""`` leaves unmatched notices in INBOX."""

    enabled: bool = False
    new_mail_only: bool = True
    default_folder: str = KEEP_IN_INBOX
    backlog_days: int = 1
    max_messages: int = 50
    only_seen: bool = False
    min_age_hours: int = 0
    keep_open_questions: bool = False
    agents: Mapping[str, str] = field(default_factory=dict)
    rules: tuple[FilingRule, ...] = ()

    def as_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "new_mail_only": self.new_mail_only,
            "default_folder": self.default_folder,
            "backlog_days": self.backlog_days,
            "max_messages": self.max_messages,
            "only_seen": self.only_seen,
            "min_age_hours": self.min_age_hours,
            "keep_open_questions": self.keep_open_questions,
            "agents": dict(self.agents),
            "rules": [
                {"agent": r.agent, "subject": r.subject, "folder": r.folder}
                for r in self.rules
            ],
        }


def check_folder(value: Any) -> str:
    """A folder path relative to the filing parent, ``/``-separated; ``""`` = INBOX,
    ``"/"`` = the parent itself.

    Refused: an absolute path, ``.``/``..`` or empty components, control
    characters, and IMAP wildcards. The folder must also exist under the
    parent on the server; that is checked when filing.
    """
    text = "" if value is None else str(value).strip()
    if text.casefold() in _KEEP_WORDS:
        return KEEP_IN_INBOX
    if text == PARENT_ITSELF:
        return PARENT_ITSELF
    parts = [part.strip() for part in text.split("/")]
    bad = (
        _CONTROL.search(text)
        or any(part in ("", ".", "..") for part in parts)
        or any(char in text for char in '*%"\\')
        or len(text) > 200
    )
    if bad:
        raise FilingConfigError(f"not a usable folder name: {text!r}")
    return "/".join(parts)


def _rule(raw: Any, index: int) -> FilingRule:
    if not isinstance(raw, Mapping) or "folder" not in raw:
        raise FilingConfigError(f"rules[{index}] needs a mapping with 'folder'")
    unknown = set(raw) - {"folder", "agent", "subject"}
    if unknown:
        raise FilingConfigError(f"rules[{index}] has unknown keys {sorted(unknown)}")
    agent, subject = raw.get("agent"), raw.get("subject")
    if agent is None and subject is None:
        raise FilingConfigError(f"rules[{index}] needs 'agent' and/or 'subject'")
    if subject is not None:
        try:
            re.compile(str(subject))
        except re.error as exc:
            raise FilingConfigError(
                f"rules[{index}].subject is not a regular expression: {exc}"
            ) from None
    return FilingRule(
        folder=check_folder(raw["folder"]),
        agent=None if agent is None else str(agent),
        subject=None if subject is None else str(subject),
    )


def _bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in _TRUE


def _pick(
    direct: Any, merged: Mapping[str, Any], key: str, default: Any, environ
) -> Any:
    """direct -> YAML -> environment -> default."""
    if direct is not None:
        return direct
    if merged.get(key) is not None:
        return merged[key]
    env = environ.get(ENV_PREFIX + key.upper())
    return default if env is None else env


def _count(value: Any, key: str, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise FilingConfigError(f"{key} must be a whole number") from None
    if not low <= number <= high:
        raise FilingConfigError(f"{key} must be between {low} and {high}")
    return number


def filing_config_paths(
    config_path: Path | str | None = None, environ: Mapping[str, str] | None = None
) -> list[Path]:
    """Config files in ascending precedence (knob file, user config, env, explicit)."""
    environ = os.environ if environ is None else environ
    base = environ.get("SCITEX_DIR")
    root = Path(base).expanduser() if base else Path("~").expanduser() / ".scitex"
    paths = [
        root / "notification" / KNOB_FILE,
        root / "notification" / "config.yaml",
    ]
    env_path = environ.get("SCITEX_NOTIFICATION_CONFIG")
    if env_path:
        paths.append(Path(env_path).expanduser())
    if config_path:
        paths.append(Path(config_path).expanduser())
    return paths


def load_filing_config(
    config_path: Path | str | None = None,
    *,
    enabled: bool | None = None,
    new_mail_only: bool | None = None,
    default_folder: str | None = None,
    backlog_days: int | None = None,
    max_messages: int | None = None,
    environ: Mapping[str, str] | None = None,
) -> FilingConfig:
    """Resolve the knob; raises FilingConfigError on an entry that cannot be used.

    ``environ`` (default: the process environment) supplies ``SCITEX_DIR``,
    ``SCITEX_NOTIFICATION_CONFIG`` and the ``SCITEX_NOTIFICATION_NOTICE_FILING_*``
    fallbacks.
    """
    environ = os.environ if environ is None else environ
    merged: dict[str, Any] = {}
    for path in filing_config_paths(config_path, environ):
        merged.update(_read_yaml_section(path, SECTION))
    agents = merged.get("agents") or {}
    rules = merged.get("rules") or []
    if not isinstance(agents, Mapping):
        raise FilingConfigError("agents must map an agent name (glob) to a folder")
    if not isinstance(rules, list):
        raise FilingConfigError("rules must be a list")
    return FilingConfig(
        enabled=_bool(_pick(enabled, merged, "enabled", False, environ)),
        new_mail_only=_bool(
            _pick(new_mail_only, merged, "new_mail_only", True, environ)
        ),
        default_folder=check_folder(
            _pick(default_folder, merged, "default_folder", KEEP_IN_INBOX, environ)
        ),
        backlog_days=_count(
            _pick(backlog_days, merged, "backlog_days", 1, environ),
            "backlog_days",
            0,
            3650,
        ),
        max_messages=_count(
            _pick(max_messages, merged, "max_messages", 50, environ),
            "max_messages",
            1,
            MAX_MESSAGES_LIMIT,
        ),
        only_seen=_bool(_pick(None, merged, "only_seen", False, environ)),
        min_age_hours=_count(
            _pick(None, merged, "min_age_hours", 0, environ), "min_age_hours", 0, 8760
        ),
        keep_open_questions=_bool(
            _pick(None, merged, "keep_open_questions", False, environ)
        ),
        agents={str(k): check_folder(v) for k, v in agents.items()},
        rules=tuple(_rule(raw, index) for index, raw in enumerate(rules)),
    )


RESCUE_SECTION = "junk_rescue"


def load_junk_rescue_enabled(
    config_path: Path | str | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> bool:
    """The knob ``notification.junk_rescue.enabled`` (default false).

    It gates only the automatic rescue after a send (``notices rescue
    --auto``); a rescue run by hand does not read it. Same files, in the
    same order, as the filing knob.
    """
    environ = os.environ if environ is None else environ
    merged: dict[str, Any] = {}
    for path in filing_config_paths(config_path, environ):
        merged.update(_read_yaml_section(path, RESCUE_SECTION))
    return _bool(merged.get("enabled", False))


def resolve_folder(config: FilingConfig, agent: str | None, subject: str = "") -> str:
    """The folder (relative to the filing parent) for one notice; ``""`` = INBOX.

    Order: the first matching entry of ``rules``; then ``agents`` by exact
    name; then ``agents`` by glob, in the order written; then
    ``default_folder``.
    """
    agent = agent or ""
    for rule in config.rules:
        if rule.matches(agent, subject or ""):
            return rule.folder
    if agent in config.agents:
        return config.agents[agent]
    for pattern, folder in config.agents.items():
        if fnmatch.fnmatchcase(agent, pattern):
            return folder
    return config.default_folder


# EOF
