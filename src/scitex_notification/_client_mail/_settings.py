#!/usr/bin/env python3
"""The setting file: which agent may read which client's mail about which case.

The file is the border of this reader, so it is refused unless it belongs to
root or to the user who runs the command and nobody else can write to it.
There is no search path and no merging: one file, named by the launcher.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import stat
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ._auth import is_own_domain
from ._headers import ADDRESS, normalise_words

MAX_SETTING_BYTES = 1024 * 1024
MIN_WORD_CHARS = 2
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_DOMAIN = re.compile(rf"{_LABEL}(?:\.{_LABEL})+")
#: Under these every company or every person has a domain or an address.
_SHARED = re.compile(
    r"(?:ac|ad|co|com|ed|edu|geo|go|gob|gouv|gov|gr|id|lg|mil|ne|net|or|org)\.[a-z]{2}"
    r"|(?:gmail|googlemail|outlook|hotmail|live|icloud|me|aol|yahoo|proton|gmx)\.[a-z]{2,4}"
    r"|(?:yahoo|hotmail|outlook|live)\.co\.[a-z]{2}|protonmail\.com"
    r"|docomo\.ne\.jp|ezweb\.ne\.jp|au\.com|softbank\.ne\.jp|i\.softbank\.jp"
)
_KEYS = {
    "mailbox",
    "since",
    "subject_words",
    "addresses",
    "domains",
    "save_to",
    "show_unverified_body",
}


class SettingsRefused(Exception):
    """The setting file cannot be trusted or does not allow this; nothing is read."""


@dataclass(frozen=True)
class ClientCase:
    """One case one agent may read. All values are checked and normalised."""

    agent: str
    case: str
    mailbox: str
    since: dt.date
    words: tuple[str, ...]
    addresses: frozenset[str]
    domains: tuple[str, ...]
    save_to: Path | None = None
    show_unverified_body: bool = False

    @property
    def search_domains(self) -> tuple[str, ...]:
        """Every domain a listed sender can have (for the server-side search)."""
        exact = {address.rsplit("@", 1)[1] for address in self.addresses}
        return tuple(sorted(exact | set(self.domains)))

    def allows_sender(self, address: str) -> bool:
        """The exact address, or a listed domain or a true subdomain of it."""
        address = address.lower()
        if address in self.addresses:
            return True
        domain = address.rsplit("@", 1)[-1]
        return any(domain == d or domain.endswith("." + d) for d in self.domains)


def _check_owner(info: os.stat_result, what: str, sticky_ok: bool = False) -> None:
    if info.st_uid not in (0, os.geteuid()):
        raise SettingsRefused(f"{what} belongs to neither root nor the current user")
    if info.st_mode & 0o022 and not (sticky_ok and info.st_mode & stat.S_ISVTX):
        raise SettingsRefused(f"{what} can be written by others")


def _read_trusted(path: Path) -> str:
    """The file's text, after checking the opened file and the folder it lies in."""
    if not path.is_absolute():
        raise SettingsRefused("the setting file needs an absolute path")
    try:
        _check_owner(path.parent.stat(), "the folder of the setting file", True)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        raise SettingsRefused(
            f"the setting file cannot be opened ({exc.strerror})"
        ) from None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise SettingsRefused("the setting file is not a regular file")
        _check_owner(info, "the setting file")
        data = stream.read(MAX_SETTING_BYTES + 1)
    if len(data) > MAX_SETTING_BYTES:
        raise SettingsRefused("the setting file is too large")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise SettingsRefused("the setting file is not UTF-8") from None


def _parse(text: str) -> Any:
    """YAML without duplicate keys (a second ``agent-1:`` would silently win)."""
    import yaml

    class Loader(yaml.SafeLoader):
        pass

    def mapping(loader, node):
        keys = [
            loader.construct_object(key, deep=True)
            for key, _ in node.value
            if key.tag != "tag:yaml.org,2002:merge"  # `<<: *case`
        ]
        if len({str(key) for key in keys}) != len(keys):
            raise SettingsRefused(
                f"a key stands twice (line {node.start_mark.line + 1})"
            )
        return loader.construct_mapping(node, deep=True)

    Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
    try:
        return yaml.load(text, Loader=Loader)  # a SafeLoader subclass
    except (yaml.YAMLError, ValueError, TypeError) as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" (line {mark.line + 1})" if mark else ""
        raise SettingsRefused(f"the setting file is not valid YAML{where}") from None


def _senders(raw: Any, key: str, pattern: re.Pattern) -> list[str]:
    """``- x`` or ``- {address: x, source: "where it came from"}`` per entry."""
    if raw is None:
        return []
    field = {"addresses": "address", "domains": "domain"}[key]
    if not isinstance(raw, list):
        raise SettingsRefused(f"{key} must be a list")
    found = []
    for number, item in enumerate(raw, 1):
        if isinstance(item, Mapping):
            if not set(item) <= {field, "source"} or field not in item:
                raise SettingsRefused(f"{key}[{number}] takes '{field}' and 'source'")
            item = item[field]
        value = item.strip().lower() if isinstance(item, str) else ""
        if not pattern.fullmatch(value):
            raise SettingsRefused(f"{key}[{number}] is not a full {field}")
        if key == "addresses" and not _DOMAIN.fullmatch(value.rsplit("@", 1)[1]):
            raise SettingsRefused(f"{key}[{number}] is not a full {field}")
        found.append(value)
    return found


def _since(raw: Any) -> dt.date:
    if isinstance(raw, str):
        try:
            raw = dt.date.fromisoformat(raw.strip())
        except ValueError:
            raw = None
    if not isinstance(raw, dt.date) or isinstance(raw, dt.datetime):
        raise SettingsRefused("since must be a date, YYYY-MM-DD")
    return raw


def _words(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, list) or not raw:
        raise SettingsRefused("subject_words must be a list with at least one word")
    words = tuple(normalise_words(w) if isinstance(w, str) else "" for w in raw)
    if any(len(word) < MIN_WORD_CHARS for word in words):
        raise SettingsRefused(
            f"each subject word needs quotes and {MIN_WORD_CHARS} characters or more"
        )
    if any(sum(c.isalnum() for c in word) < MIN_WORD_CHARS for word in words):
        raise SettingsRefused("a subject word without letters or digits is too wide")
    return words


def _save_to(raw: Any) -> Path | None:
    if raw is None:
        return None
    path = Path(raw) if isinstance(raw, str) else Path()
    if not path.is_absolute() or ".." in path.parts:
        raise SettingsRefused("save_to must be an absolute path without '..'")
    return path


def _case(agent: str, name: str, raw: Any) -> ClientCase:
    if not isinstance(raw, Mapping):
        raise SettingsRefused("the case entry must be a mapping")
    if unknown := {str(key) for key in raw} - _KEYS:
        raise SettingsRefused(f"the case entry has unknown keys {sorted(unknown)}")
    mailbox = str(raw.get("mailbox") or "").strip().lower()
    if not ADDRESS.fullmatch(mailbox):
        raise SettingsRefused("mailbox must be one full address")
    addresses = _senders(raw.get("addresses"), "addresses", ADDRESS)
    domains = _senders(raw.get("domains"), "domains", _DOMAIN)
    if not addresses and not domains:
        raise SettingsRefused("the case needs addresses or domains")
    for number, domain in enumerate(domains, 1):
        if _SHARED.fullmatch(domain):
            raise SettingsRefused(f"domains[{number}] is too wide: many people use it")
    own = mailbox.rsplit("@", 1)[1]
    for sender in [*domains, *(address.rsplit("@", 1)[1] for address in addresses)]:
        # The server vouches for mail from outside only.
        if is_own_domain(sender, own) or is_own_domain(own, sender):
            raise SettingsRefused("a sender of the mailbox's own domain is no client")
    unverified = raw.get("show_unverified_body", False)
    if not isinstance(unverified, bool):
        raise SettingsRefused("show_unverified_body must be true or false")
    return ClientCase(
        agent=agent,
        case=name,
        mailbox=mailbox,
        since=_since(raw.get("since")),
        words=_words(raw.get("subject_words")),
        addresses=frozenset(addresses),
        domains=tuple(sorted(set(domains))),
        save_to=_save_to(raw.get("save_to")),
        show_unverified_body=unverified,
    )


def load_case(path: Path | str, agent: str, case: str) -> ClientCase:
    """The entry ``agents.<agent>.<case>`` of the setting file, or SettingsRefused.

    ``agent`` is what the caller says it is, not a proof of who calls. An
    unknown agent and an unknown case get the same answer.
    """
    data = _parse(_read_trusted(Path(path)))
    agents = data.get("agents") if isinstance(data, Mapping) else None
    if not isinstance(agents, Mapping) or set(data) != {"agents"}:
        raise SettingsRefused("the setting file needs the one top-level key 'agents'")
    cases = agents.get(agent) if _NAME.fullmatch(agent) else None
    if not isinstance(cases, Mapping) or not _NAME.fullmatch(case) or case not in cases:
        raise SettingsRefused("the setting file does not allow this agent this case")
    return _case(agent, case, cases[case])


# EOF
