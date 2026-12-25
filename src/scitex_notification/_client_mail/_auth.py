#!/usr/bin/env python3
"""SPF, DKIM and DMARC as the mailbox's own server recorded them.

Only the topmost Authentication-Results (RFC 8601) counts, and only when it
names the pinned server. The value contains text the sender chose (envelope
address, comments), so quoted strings and comments are taken apart before the
clauses are split.

What this cannot see: a server that writes no such header and also leaves one
in place that the sender forged under the server's own name. RFC 8601 section
5 tells servers to remove those; pin only a server that does.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ._headers import Fields, values

METHODS = ("spf", "dkim", "dmarc")
_RESULT = re.compile(r"(spf|dkim|dmarc)(?:\s*/\s*\d+)?\s*=\s*([a-z]+)(?=\s|$)", re.I)
_PROPERTY = re.compile(r"([A-Za-z][\w.-]*)\s*=\s*(\S+)")
_TRACE = re.compile(r"(?:from\s+(\S+)\s+)?by\s+(\S+)", re.I)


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


def _written_by(fields: Fields, server: str) -> bool:
    """Every Received above the topmost result is a hop of the pinned server.

    The server puts its result at the very top or directly below its own
    Received; hand-overs inside it may follow above. Anything else means the
    result travelled here from somewhere before the last delivery.
    """
    above = []
    for name, value in fields:
        if name == "authentication-results":
            break
        if name == "received":
            match = _TRACE.match((_structure(value) or "").strip())
            above.append(
                tuple((g or "").lower() for g in match.groups())
                if match
                else ("?", "?")
            )
    if not above:
        return True
    return above[-1][1] == server and all(hop[0] in ("", server) for hop in above[:-1])


def read_auth(fields: Fields, sender: str, server: str) -> AuthResult:
    """The pinned server's verdicts, and whether they vouch for ``sender``.

    Verified: ``dmarc=pass`` for the sender's domain, or ``dkim=pass`` signed
    by that domain or a subdomain of it, and no DMARC result other than pass
    that says ``fail``. SPF alone never counts: it does not look at From.
    """
    server = server.strip().lower()
    found = values(fields, "authentication-results")
    text = _structure(found[0]) if found and server else None
    if text is None:
        return AuthResult()
    head, *clauses = text.split(";")
    if not head.split() or head.split()[0].lower() != server:
        return AuthResult()
    if not _written_by(fields, server):
        return AuthResult()
    domain = _domain(sender)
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
            signer = _domain(
                properties.get("header.d") or properties.get("header.i", "")
            )
            vouched |= signer == domain or signer.endswith("." + domain)
    summary = " ".join(
        f"{method}={','.join(dict.fromkeys(verdicts)) or 'none'}"
        for method, verdicts in results.items()
    )
    return AuthResult(summary, vouched and "fail" not in results["dmarc"])


# EOF
