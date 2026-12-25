#!/usr/bin/env python3
"""SPF, DKIM and DMARC as the mailbox's own server recorded them.

Only the topmost Authentication-Results (RFC 8601) counts, and only when it
names the pinned server. The value contains text the sender chose (envelope
address, comments), so quoted strings and comments are taken apart before the
clauses are split.

The place counts as well as the name: the result must follow the server's own
entry ``Received``, and above that only hand-overs inside the server may stand
(a mail filter, the delivery to the mailbox). Without a ``Received`` nothing is
confirmed.

What this cannot see: a server that writes no result for a mail and leaves one
in place that the sender forged under its name. RFC 8601 section 5 tells servers
to remove those; pin only a server that does both.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass

from ._headers import Fields, values

#: A longer Received line is not looked at; the mail is then not confirmed.
MAX_TRACE = 4000
METHODS = ("spf", "dkim", "dmarc")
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


def _written_by(fields: Fields, server: str) -> bool:
    """The topmost result belongs to ``server``'s own entry hop.

    The nearest Received above it is the one the server wrote when it took the
    mail; every Received above that is a hand-over inside the server.
    """
    above = []
    for name, value in fields:
        if name == "authentication-results":
            break
        if name == "received":
            plain = " ".join(value.split())
            above.append(_TRACE.match(plain) if len(plain) <= MAX_TRACE else None)
    if not above or above[-1] is None:
        return False
    return above[-1]["by"].lower() == server and all(
        _is_inside(hop, server) for hop in above[:-1]
    )


def is_own_domain(domain: str, own_domain: str) -> bool:
    return domain == own_domain or domain.endswith("." + own_domain)


def read_auth(fields: Fields, sender: str, server: str, own_domain: str) -> AuthResult:
    """The pinned server's verdicts, and whether they vouch for ``sender``.

    Verified: ``dmarc=pass`` for the sender's domain, or ``dkim=pass`` signed
    by that domain or a subdomain of it, and no DMARC result other than pass
    that says ``fail``. SPF alone never counts: it does not look at From, nor
    does a DKIM result that does not name the signing domain (``header.d``).
    Mail that claims to come from the mailbox's ``own_domain`` is never verified.
    """
    server = server.strip().lower()
    found = values(fields, "authentication-results")
    text = _structure(found[0]) if found and server else None
    if text is None:
        return AuthResult()
    # The name as the server writes it: no quotes, no comment before it.
    if not re.match(rf"{re.escape(server)}\s*;", found[0], re.I):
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
