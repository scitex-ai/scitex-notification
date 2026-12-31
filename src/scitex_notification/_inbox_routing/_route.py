#!/usr/bin/env python3
"""Pick the one agent for an unthreaded operator mail: a pure function.

Every agent runs the same function on the same mail with the same knob, so
every agent gets the same answer without talking to another agent. Routing
says who answers; it says nothing about who sent the mail (see the package
skill: an unthreaded mail stays unauthenticated).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .._notice import subject_agent
from ._config import RoutingConfig

TAG = "tag"
KEYWORD = "keyword"
AMBIGUOUS = "ambiguous"
NO_MATCH = "no-match"
# "[office] ...", "@office ...", "office: ...", "office さん、..." at the very start of a line.
_TAG = re.compile(
    r"^\s*(?:\[([^\]\s]{1,128})\]|@(\S{1,128})|([^\s:：]{1,128})\s*[:：]"
    r"|([A-Za-z0-9._@-]{1,128})\s*(?:さん|さま|様))"
)
_REPLY_PREFIX = re.compile(r"^\s*((re|fwd?|aw|sv|返信|転送)\s*[:：]\s*)+", re.I)


@dataclass(frozen=True)
class Route:
    """Who answers, and why. ``candidates`` are the keyword matches seen."""

    agent: str
    how: str
    candidates: tuple[str, ...] = ()

    @property
    def needs_dispatch(self) -> bool:
        """The dispatcher has to choose: no rule named exactly one agent."""
        return self.how in (AMBIGUOUS, NO_MATCH)

    def as_dict(self) -> dict:
        return {
            "agent": self.agent,
            "how": self.how,
            "candidates": list(self.candidates),
        }


def _tagged(line: str, config: RoutingConfig) -> str | None:
    match = _TAG.match(line)
    if not match:
        return None
    word = next(group for group in match.groups() if group)
    return config.known_name(word.rstrip(",."))


def named_agent(text: str, config: RoutingConfig) -> str | None:
    """The agent a line names at its start.

    ``[office]``, ``@office``, ``office:`` and the Japanese address ``office さん``.

    A notice subject tag names its agent too: ``[SciTeX-office]`` and the older
    ``[SciTeX][office]`` both give ``office``.
    """
    tagged = config.known_name(subject_agent(text or "") or "")
    return tagged or _tagged(_REPLY_PREFIX.sub("", text or ""), config)


def route_mail(subject: str, body: str, config: RoutingConfig) -> Route:
    """The agent for one mail.

    Order: a tag at the start of the subject, then at the start of the first
    non-empty body line; then keywords (the agent matching the most of its
    own keywords, anywhere in subject or body, case ignored). One of
    ``general_agents`` counts only when no other agent matches. A tie or no
    match goes to the dispatcher, marked so it knows it has to choose.
    """
    first_line = next((line for line in (body or "").splitlines() if line.strip()), "")
    for text in (subject, first_line):
        agent = named_agent(text, config)
        if agent:
            return Route(agent, TAG)
    haystack = f"{subject or ''}\n{body or ''}".casefold()
    scores = {
        name: sum(1 for word in dict.fromkeys(words) if word.casefold() in haystack)
        for name, words in config.agents.items()
    }
    hits = tuple(name for name, score in scores.items() if score)
    if not hits:
        return Route(config.dispatcher, NO_MATCH)
    rivals = [name for name in hits if name not in config.general_agents] or hits
    best = max(scores[name] for name in rivals)
    winners = [name for name in rivals if scores[name] == best]
    if len(winners) == 1:
        return Route(winners[0], KEYWORD, hits)
    return Route(config.dispatcher, AMBIGUOUS, hits)


# EOF
