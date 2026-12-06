#!/usr/bin/env python3
"""Claims: exactly one owner per unthreaded mail, written once and visible.

A claim is one JSON file named by the hash of the mail's key. It is created
with a hard link from a finished temporary file, which the filesystem performs
atomically and refuses when the name exists: of any number of agents claiming
at once, one wins and the rest read the winner's record. The guarantee holds
among the agents that share the claims directory.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from ._config import AGENT_NAME, RoutingConfig
from ._route import AMBIGUOUS, NO_MATCH, Route

ANSWER = "answer"
DISPATCH = "dispatch"
SKIP = "skip"
FALLBACK = "fallback"
ASSIGNED = "assigned"


class ClaimRefused(ValueError):
    """The claim or assignment cannot be made as asked; nothing was written."""


def mail_key(
    message_id: str | None = None, mailbox: str | None = None, uid: int | None = None
) -> str:
    """One stable key per mail: its Message-ID, else mailbox and IMAP UID."""
    if message_id and message_id.strip():
        return "message-id:" + message_id.strip()
    if mailbox and uid and int(uid) > 0:
        return f"uid:{mailbox.strip().lower()}/INBOX/{int(uid)}"
    raise ClaimRefused("a mail needs a Message-ID, or a mailbox and a UID")


@dataclass(frozen=True)
class Claim:
    key_sha256: str
    owner: str
    how: str
    at: str
    history: tuple[dict, ...] = ()

    def as_dict(self) -> dict:
        return {
            "key_sha256": self.key_sha256,
            "owner": self.owner,
            "how": self.how,
            "at": self.at,
            "history": list(self.history),
        }


def _agent(name: str) -> str:
    if not AGENT_NAME.fullmatch(name or ""):
        raise ClaimRefused(f"not an agent name: {name!r}")
    return name


def _stamp(now: dt.datetime | None) -> str:
    return (now or dt.datetime.now(dt.timezone.utc)).isoformat(timespec="seconds")


class ClaimStore:
    """Claim files in one directory (0700; each file 0600)."""

    def __init__(self, directory: Path | str):
        self.directory = Path(directory).expanduser()

    def _path(self, key: str) -> Path:
        return self.directory / (hashlib.sha256(key.encode()).hexdigest() + ".json")

    def _write_temp(self, claim: Claim) -> Path:
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        temp = self.directory / f".{claim.key_sha256[:16]}.{secrets.token_hex(8)}.tmp"
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(claim.as_dict(), stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        return temp

    def get(self, key: str) -> Claim | None:
        try:
            data = json.loads(self._path(key).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        return Claim(
            data["key_sha256"],
            data["owner"],
            data["how"],
            data["at"],
            tuple(data.get("history", ())),
        )

    def claim(
        self, key: str, agent: str, how: str, now: dt.datetime | None = None
    ) -> tuple[bool, Claim]:
        """Try to own ``key``. Returns (won, the record that now stands)."""
        path = self._path(key)
        mine = Claim(path.stem, _agent(agent), how, _stamp(now))
        temp = self._write_temp(mine)
        try:
            os.link(temp, path)  # atomic; FileExistsError when already claimed
        except FileExistsError:
            return False, self.get(key)
        finally:
            temp.unlink()
        return True, mine

    def assign(
        self, key: str, to: str, by: str, now: dt.datetime | None = None
    ) -> Claim:
        """Hand an already claimed mail to ``to``; only its owner may do so."""
        current = self.get(key)
        if current is None:
            raise ClaimRefused("this mail is not claimed; claim it first")
        if current.owner != _agent(by):
            raise ClaimRefused(f"only the owner ({current.owner}) can hand it on")
        step = {"from": current.owner, "to": _agent(to), "at": _stamp(now)}
        updated = Claim(
            current.key_sha256, to, ASSIGNED, step["at"], (*current.history, step)
        )
        temp = self._write_temp(updated)
        os.replace(temp, self._path(key))
        return updated


@dataclass(frozen=True)
class Decision:
    """What the asking agent does with one mail."""

    action: str  # ANSWER | DISPATCH | SKIP
    owner: str  # the agent that owns the mail now ("" = nobody yet)
    reason: str

    def as_dict(self) -> dict:
        return {"action": self.action, "owner": self.owner, "reason": self.reason}


def _owned(claim: Claim, agent: str) -> Decision:
    if claim.owner != agent:
        return Decision(SKIP, claim.owner, f"claimed by {claim.owner}")
    if claim.how in (AMBIGUOUS, NO_MATCH):
        return Decision(DISPATCH, agent, f"yours to answer or assign ({claim.how})")
    return Decision(ANSWER, agent, f"yours ({claim.how})")


def decide(
    key: str,
    route: Route,
    agent: str,
    config: RoutingConfig,
    store: ClaimStore,
    *,
    received: dt.datetime | None = None,
    now: dt.datetime | None = None,
    apply: bool = True,
) -> Decision:
    """Answer, dispatch or skip. With ``apply`` False nothing is written.

    The routed agent claims and answers. Everyone else skips, except the
    fallback owner once the mail has waited ``claim_wait_minutes`` unclaimed.
    A mail no rule placed goes to the dispatcher, who claims it and then
    either answers or hands it on with :meth:`ClaimStore.assign`.
    """
    _agent(agent)
    now = now or dt.datetime.now(dt.timezone.utc)
    existing = store.get(key)
    if existing:
        return _owned(existing, agent)
    how = route.how
    if route.agent != agent:
        waited = (now - received).total_seconds() / 60 if received else 0
        if agent != config.fallback_owner or waited < config.claim_wait_minutes:
            return Decision(SKIP, "", f"routed to {route.agent} ({route.how})")
        how = FALLBACK
    if not apply:
        would = DISPATCH if how != FALLBACK and route.needs_dispatch else ANSWER
        return Decision(would, "", f"would claim ({how})")
    _won, claim = store.claim(key, agent, how, now)
    return _owned(claim, agent)


# EOF
