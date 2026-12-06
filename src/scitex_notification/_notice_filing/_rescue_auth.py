#!/usr/bin/env python3
"""Did the receiving server vouch for a notice's sender? (junk rescue's gate)

Reads two header fields the receiving server writes on top of a delivered
message: the topmost Authentication-Results (RFC 8601) and the topmost
Received. Nothing here talks to a server.
"""

from __future__ import annotations

import re

_VERDICT = re.compile(r"\b(spf|dkim|dmarc)\s*=\s*([a-z]+)", re.IGNORECASE)
_AUTH_PASS = re.compile(r"^auth\s*=\s*pass(?:\s|$)", re.IGNORECASE)
_SMTP_AUTH = re.compile(r'(?<![\w.])smtp\.auth\s*=\s*(?:"([^"\r\n]+)"|([^\s;]+))', re.I)
_TRACE = re.compile(r"^(?:from\s+\S+\s+)?by\s+([A-Za-z0-9.-]+)\s+with\s+([\w-]+)", re.I)
# RFC 3848: the receiving server writes these only for a session that logged in.
_AUTHENTICATED = ("esmtpa", "esmtpsa")
_COMMENT = re.compile(r"\([^()]*\)")
_DKIM_DOMAIN = re.compile(r"\bheader\.(?:d|i)\s*=\s*(?:[^\s;@]*@)?([^\s;]+)", re.I)
_DMARC_DOMAIN = re.compile(r"\bheader\.from\s*=\s*(?:[^\s;@]*@)?([^\s;]+)", re.I)


def auth_summary(header) -> str:
    """Verdicts from the receiving server's topmost Authentication-Results header.

    The same reading as the inbox reader's ``auth_summary``: ``spf=``,
    ``dkim=`` and ``dmarc=`` results of the first such header, lower-cased,
    or ``"none"`` when the server recorded nothing.
    """
    value = header.get("Authentication-Results")
    if not value:
        return "none"
    verdicts = [
        f"{m.group(1).lower()}={m.group(2).lower()}"
        for m in _VERDICT.finditer(str(value))
    ]
    return " ".join(dict.fromkeys(verdicts)) or "none"


def _aligned(found: str, domain: str) -> bool:
    found = found.strip().strip('"').rstrip(".").lower()
    return found == domain or found.endswith("." + domain)


def authserv_id(header) -> str:
    """Return the first Authentication-Results header's server identifier."""
    value = str(header.get("Authentication-Results", ""))
    server, delimiter, _ = value.partition(";")
    parts = server.split()
    return parts[0].casefold() if delimiter and parts else ""


def received_trace(header) -> dict:
    """``by`` host and ``with`` protocol of the topmost Received header.

    Comments are dropped first, so no client address or host note is kept.
    """
    value = str(header.get("Received", ""))
    while (without_comments := _COMMENT.sub(" ", value)) != value:
        value = without_comments
    match = _TRACE.match(value.partition(";")[0].strip())
    by, protocol = (match[1].casefold(), match[2].casefold()) if match else ("", "")
    return {"by": by, "with": protocol, "authenticated": protocol in _AUTHENTICATED}


def received_submission(header, authserv: str) -> bool:
    """True when the topmost Received is the pinned server's authenticated hop."""
    trace = received_trace(header)
    return trace["authenticated"] and trace["by"] == authserv.strip().casefold()


def _submitted_as(header, clauses, sender: str, authserv: str) -> bool:
    """``auth=pass`` and ``smtp.auth`` naming exactly ``sender``, in one clause.

    Every ``smtp.auth`` in the header must be the sender's own login, and the
    topmost Received must be the pinned server's authenticated hop.
    """
    wanted = sender.strip().casefold()
    clauses = [_COMMENT.sub(" ", clause).strip() for clause in clauses]
    logins = [
        (quoted or bare).casefold()
        for clause in clauses
        for quoted, bare in _SMTP_AUTH.findall(clause)
    ]
    if not logins or any(login != wanted for login in logins):
        return False
    if not any(_AUTH_PASS.match(c) and _SMTP_AUTH.search(c) for c in clauses):
        return False
    return received_submission(header, authserv)


def sender_verified(header, sender: str, authserv: str) -> bool:
    """True only when the pinned receiving server vouches for ``sender``.

    The topmost Authentication-Results header must carry exactly the
    authserv-id ``authserv`` and no ``fail`` anywhere in it (softfail and
    permfail included). Then either a ``dkim=pass`` / ``dmarc=pass`` aligned
    with the sender's domain, or ``auth=pass`` with ``smtp.auth`` equal to
    the sender's address and a topmost Received written by that same server
    for an authenticated session. No pin, no header, another server's id,
    ``auth=pass`` alone or another login all give False.
    """
    pin = (authserv or "").strip().casefold()
    value = str(header.get("Authentication-Results", ""))
    if not pin or not value or authserv_id(header) != pin:
        return False
    if "fail" in value.casefold():
        return False
    clauses = [" ".join(clause.split()) for clause in value.split(";")[1:]]
    if _submitted_as(header, clauses, sender, authserv):
        return True
    domain = sender.rsplit("@", 1)[-1].lower()
    for clause in clauses:
        for method, pattern in (("dkim", _DKIM_DOMAIN), ("dmarc", _DMARC_DOMAIN)):
            if not re.search(rf"\b{method}\s*=\s*pass\b", clause, re.I):
                continue
            if any(_aligned(d, domain) for d in pattern.findall(clause)):
                return True
    return False


# EOF
