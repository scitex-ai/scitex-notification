#!/usr/bin/env python3
"""Where does a mail server write its own result, and on every mail from outside?

:class:`._auth.MailServer` must be told the place. Count over the mails that are
already there, spam above all. When every result stands above the entry hop, pin
``above``: a sender cannot write there. When they stand below it, a forged one
would stand in the same place; pin ``below`` only when ``outside_without_result``
and ``result_further_down`` stay 0, which says that the server always writes one.

:func:`count_server_results` returns numbers only, nothing of any mail;
:func:`describe_server_result` says the same of one mail, to find the exceptions.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable

from ._auth import _RESULT, METHODS, _structure, entry_hop
from ._headers import Fields, read_fields

NO_RESULT = "outside_without_result"
GROUPS = ("outside", "inside", "made_by_server", "from_own_host", "unclear")
_LOGGED_IN = ("esmtpa", "esmtpsa")


def count_server_results(
    headers: Iterable[bytes], server: str, own_hosts: Iterable[str] = ()
) -> dict[str, int]:
    """Count what ``server`` wrote on mails, given each mail's raw header.

    Every mail is one of: ``outside`` (another machine handed it over without a
    login), ``inside`` (sent with a login), ``made_by_server`` (no machine handed
    it over, such as a bounce), ``from_own_host`` (see below), ``unclear`` (its way
    cannot be read). Of those from outside are counted: where the server's result
    stands, how many have none, a second one under its name or one of another
    server, and what the result says.

    ``own_hosts`` are domains of the same provider, such as its other mail
    gateways. The name the server itself looked up counts, not the greeting.
    """
    own_hosts = tuple(own_hosts)
    counts = Counter({**dict.fromkeys(GROUPS, 0), "mails": 0, NO_RESULT: 0})
    for raw in headers:
        counts["mails"] += 1
        counts.update(describe_server_result(raw, server, own_hosts))
    return dict(sorted(counts.items()))


def describe_server_result(
    header: bytes, server: str, own_hosts: Iterable[str] = ()
) -> list[str]:
    """The names under which :func:`count_server_results` counts this one mail."""
    server = server.strip().lower()
    fields = read_fields(header)
    entry = entry_hop(fields, server)
    if entry is None:
        return ["unclear"]
    place, hop = entry
    if hop["source"] is None:
        return ["made_by_server"]
    if (hop["proto"] or "").lower() in _LOGGED_IN:
        return ["inside"]
    if _is_own_host(hop, own_hosts):
        return ["from_own_host"]

    results = [
        (at, value)
        for at, (name, value) in enumerate(fields)
        if name == "authentication-results"
    ]
    own = [r for r in results if re.match(rf"{re.escape(server)}\s*;", r[1], re.I)]
    seen = ["outside"]
    if len(results) > len(own):
        seen.append("outside_with_result_of_another_server")
    if len(own) > 1:
        seen.append("outside_with_two_results_under_its_name")
    if not own:
        return [*seen, NO_RESULT]

    first, value = own[0]
    seen.append(_place(fields, place, first))
    text = _structure(value)
    verdicts = [_RESULT.match(part.strip()) for part in (text or "").split(";")[1:]]
    said = {(m[1].lower(), m[2].lower()) for m in verdicts if m}
    for method in METHODS:
        words = {verdict for name, verdict in said if name == method}
        if "pass" in words:
            seen.append(f"{method}_pass")
        elif not words or words == {"none"}:
            seen.append(f"{method}_none")
        else:
            seen.append(f"{method}_not_pass")
    if not any(verdict == "pass" for _, verdict in said):
        seen.append("outside_nothing_passes")
    return seen


def _is_own_host(hop: re.Match, own_hosts: Iterable[str]) -> bool:
    looked_up = (hop["peer"] or "()")[1:-1].split()
    name = looked_up[0].lower().rstrip(".") if looked_up else ""
    domains = [domain.strip().lower().strip(".") for domain in own_hosts]
    return any(d and (name == d or name.endswith("." + d)) for d in domains)


def _place(fields: Fields, entry: int, result: int) -> str:
    if result < entry:
        return "result_above_entry_hop"
    between = {name for name, _ in fields[entry + 1 : result]}
    if between & {"received", "authentication-results"}:
        return "result_further_down"
    return "result_below_entry_hop"


# EOF
