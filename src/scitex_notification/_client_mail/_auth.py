#!/usr/bin/env python3
"""SPF, DKIM and DMARC as the mailbox's own server recorded them.

Only the topmost Authentication-Results (RFC 8601) counts, and only when it
names the pinned server. The value contains text the sender chose (envelope
address, comments), so quoted strings and comments are taken apart before the
clauses are split.

The place counts as well as the name. Servers differ, so it is pinned too. Seen
from the top a mail has hand-overs inside the server, the server's own entry
``Received``, and then all that the sender brought along.

* ``above`` the entry line: no sender can write there, so a forged result never
  counts, also when the server wrote none.
* ``below`` it, before the next ``Received``: a forged result stands in the same
  place as a real one. This is safe only with a server that writes a result on
  every mail and puts it on top (RFC 8601 section 5 tells servers to remove forged ones).

:mod:`._server_check` finds out which of the two a server does. Without an entry
line that can be read nothing is confirmed.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass

from ._headers import Fields, values

#: A longer Received line is not looked at; the mail is then not confirmed.
MAX_TRACE = 4000
METHODS = ("spf", "dkim", "dmarc")
ABOVE, BELOW = PLACES = ("above", "below")
_RESULT = re.compile(r"(spf|dkim|dmarc)(?:\s*/\s*\d+)?\s*=\s*([a-z]+)(?=\s|$)", re.I)
_PROPERTY = re.compile(r"([A-Za-z][\w.-]*)\s*=\s*(\S+)")
_COMMENT = r"(?P<peer>\([^()]*(?:\([^()]*\)[^()]*)*\))"
_TRACE = re.compile(
    rf"(?:from\s+(?P<source>[^\s()]+)\s*{_COMMENT}?\s*)?"
    r"by\s+(?P<by>[A-Za-z0-9.-]+)(?:\s|$)(?:.*?\bwith\s+(?P<proto>[\w-]+))?",
    re.I,
)
_ADDRESS = re.compile(r"\[(?:IPv6:)?([0-9A-Fa-f:.]+)\]")


@dataclass(frozen=True)
class MailServer:
    """The mailbox's own server: its name, and where it writes its result."""

    name: str
    result_place: str

    def __post_init__(self):
        if not self.name.strip() or self.result_place not in PLACES:
            raise ValueError(f"a mail server needs a name and one of {PLACES}")
        object.__setattr__(self, "name", self.name.strip().lower())


@dataclass(frozen=True)
class AuthResult:
    """``summary`` is made of our own words only, never of header text."""

    summary: str = "none"
    verified: bool = False


def _structure(value: str) -> str | None:
    """``value`` without comments and with harmless quoted strings; None if broken."""
    out, depth, quoted, escaped = [], 0, False, False
    for char in value:
        if escaped:
            escaped = False
            char = "_"
        elif char == "\\" and (depth or quoted):
            escaped = True
            continue
        elif char == '"' and not depth:
            quoted = not quoted
            continue
        elif quoted:
            char = char if char.isalnum() or char in "@.-_" else "_"
        elif char == "(":
            depth += 1
            out.append(" ")
            continue
        elif char == ")":
            depth -= 1
            if depth < 0:
                return None
            continue
        if not depth:
            out.append(char)
    return None if depth or quoted or escaped else "".join(out)


def _domain(value: str) -> str:
    return value.rsplit("@", 1)[-1].rstrip(".").lower()


def _is_inside(hop: re.Match | None, server: str) -> bool:
    """A hand-over within ``server``, not a stranger who greets with its name.

    The name after ``from`` is what the other side said. What the server itself
    saw stands in brackets: its own name, or a local address. Only a local
    delivery (LMTP) has no brackets.
    """
    if hop is None or (hop["source"] or "").lower() != server:
        return False
    if hop["peer"] is None:
        return (hop["proto"] or "").lower().startswith("lmtp")
    peer = hop["peer"][1:-1].split()
    if peer and peer[0].lower().rstrip(".") == server:
        return True
    found = _ADDRESS.findall(hop["peer"])
    try:
        address = ipaddress.ip_address(found[0]) if len(found) == 1 else None
    except ValueError:
        return False
    return address is not None and (address.is_loopback or _is_local(address))


def _is_local(address) -> bool:
    nets = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
    return any(address in ipaddress.ip_network(net) for net in nets)


def entry_hop(fields: Fields, server: str) -> tuple[int, re.Match] | None:
    """(place, Received line) where ``server`` took the mail from outside.

    It is the first Received from the top that is no hand-over inside. All that
    stands above it was written by the server, all below it was brought along.
    None when that line cannot be read or another server wrote it.
    """
    for place, (name, value) in enumerate(fields):
        if name != "received":
            continue
        plain = " ".join(value.split())
        hop = _TRACE.match(plain) if len(plain) <= MAX_TRACE else None
        if _is_inside(hop, server):
            continue
        return (place, hop) if hop and hop["by"].lower() == server else None
    return None


def _written_by(fields: Fields, server: MailServer) -> bool:
    """The topmost result stands where ``server`` writes it."""
    entry = entry_hop(fields, server.name)
    if entry is None:
        return False
    names = [name for name, _ in fields]
    result = names.index("authentication-results")
    if server.result_place == ABOVE:
        return result < entry[0]
    return result > entry[0] and "received" not in names[entry[0] + 1 : result]


def is_own_domain(domain: str, own_domain: str) -> bool:
    return domain == own_domain or domain.endswith("." + own_domain)


def read_auth(
    fields: Fields, sender: str, server: MailServer, own_domain: str
) -> AuthResult:
    """The pinned server's verdicts, and whether they vouch for ``sender``.

    Verified: ``dmarc=pass`` for the sender's domain, or ``dkim=pass`` signed
    by that domain or a subdomain of it, and no DMARC result other than pass
    that says ``fail``. SPF alone never counts: it does not look at From, nor
    does a DKIM result that does not name the signing domain (``header.d``).
    Mail that claims to come from the mailbox's ``own_domain`` is never verified.
    """
    found = values(fields, "authentication-results")
    text = _structure(found[0]) if found else None
    if text is None:
        return AuthResult()
    # The name as the server writes it: no quotes, no comment before it.
    if not re.match(rf"{re.escape(server.name)}\s*;", found[0], re.I):
        return AuthResult()
    clauses = text.split(";")[1:]
    if not _written_by(fields, server):
        return AuthResult()
    domain = _domain(sender)
    if not own_domain or is_own_domain(domain, _domain(own_domain)):
        return AuthResult()
    results: dict[str, list[str]] = {method: [] for method in METHODS}
    vouched = False
    for clause in clauses:
        clause = clause.strip()
        match = _RESULT.match(clause)
        if not match:
            continue
        method, verdict = match[1].lower(), match[2].lower()
        results[method].append(verdict if len(verdict) <= 12 else "other")
        pairs = [(k.lower(), v) for k, v in _PROPERTY.findall(clause[match.end() :])]
        properties = dict(pairs)
        if verdict != "pass" or len(properties) != len(pairs):
            continue
        if method == "dmarc":
            vouched |= _domain(properties.get("header.from", "")) == domain
        elif method == "dkim":
            signer = _domain(properties.get("header.d", ""))
            vouched |= signer == domain or signer.endswith("." + domain)
    summary = " ".join(
        f"{method}={','.join(dict.fromkeys(verdicts)) or 'none'}"
        for method, verdicts in results.items()
    )
    return AuthResult(summary, vouched and "fail" not in results["dmarc"])


# EOF
