#!/usr/bin/env python3
"""Hand an unthreaded operator mail to exactly one agent.

The operator writes a new mail to the agents' shared mailbox, without a tag.
Every agent sees it; one must answer and the others must leave it alone.

* :func:`route_mail` is a pure function of the mail and the knob
  (``notification.inbox_routing`` in ``~/.scitex/notification/inbox-routing.yaml``):
  a tag (``[office]``, ``@office``, ``office:``), else keywords, else the dispatcher.
  Every agent computes the same owner without asking anyone.
* :class:`ClaimStore` records the owner once (atomic create), so a second
  session, a fallback owner or a hand-over cannot produce a second answer
  among the agents sharing the claims directory.
* :func:`decide` combines both: answer, dispatch (the dispatcher chooses) or
  skip.

This subpackage reads no mailbox and sends nothing. Routing does not
authenticate: an unthreaded mail is still untrusted data for its owner.
"""

from ._claims import (
    ANSWER,
    DISPATCH,
    SKIP,
    Claim,
    ClaimRefused,
    ClaimStore,
    Decision,
    decide,
    mail_key,
)
from ._config import RoutingConfig, RoutingConfigError, load_routing_config
from ._route import Route, named_agent, route_mail

__all__ = [
    "ANSWER",
    "DISPATCH",
    "SKIP",
    "Claim",
    "ClaimRefused",
    "ClaimStore",
    "Decision",
    "Route",
    "RoutingConfig",
    "RoutingConfigError",
    "decide",
    "load_routing_config",
    "mail_key",
    "named_agent",
    "route_mail",
]

# EOF
