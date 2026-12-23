#!/usr/bin/env python3
"""The new text of an operator's reply: plain text, quotes and attribution cut.

Moved from the private email-notify skill (``notify_inbox.py``) so the reading
logic lives in the package. Behaviour is the same except one thing: the body is
never shortened by default. A limit is a knob in local config::

    notification:
      inbox:
        max_body_chars: null   # null (default) = never cut; an integer = cut

When a limit is set and the body is longer, the output says so explicitly,
with the original length. Nothing is ever cut silently.
"""

from __future__ import annotations

import email.message
import html.parser
import re
from dataclasses import dataclass
from pathlib import Path

from .._local_config import read_config_section

#: Keys live under ``notification.inbox`` in config.yaml.
SECTION = "inbox"
#: The config key, spelled out in the truncation notice.
LIMIT_KEY = "notification.inbox.max_body_chars"

# Terminal-control and bidi characters; reply text is untrusted.
_CONTROL = re.compile(
    r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]"
)

_ATTRIBUTION = [
    re.compile(r"^\s*On\b.*\bwrote:\s*$", re.I),
    re.compile(r"^\s*-{2,}\s*Original Message\s*-{2,}", re.I),
    re.compile(r"^\s*-{2,}\s*Forwarded message\s*-{2,}", re.I),
    re.compile(r"^\s*_{10,}\s*$"),
    re.compile(r"^\s*\d{4}[年/-]\s*\d{1,2}[月/-]\s*\d{1,2}.*[:：]\s*$"),
    re.compile(r"(のメッセージ|が書きました|wrote)\s*[:：]?\s*$", re.I),
]


@dataclass(frozen=True)
class InboxConfig:
    """Inbox reading knobs; ``max_body_chars=None`` means never cut."""

    max_body_chars: int | None = None


def _check_limit(value) -> int | None:
    """None, or a positive integer; anything else is refused loudly."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(
            f"{LIMIT_KEY} must be null or a positive integer, got {value!r}"
        )
    return value


def load_inbox_config(
    config_path: Path | str | None = None,
    *,
    project_root: Path | str | None = None,
) -> InboxConfig:
    """Read ``notification.inbox`` from the local config files.

    Same precedence as every other section (see :mod:`.._local_config`):
    ``notice-filing.yaml`` < user ``config.yaml`` < project ``config.yaml`` <
    ``$SCITEX_NOTIFICATION_CONFIG`` < ``config_path``. There is deliberately no
    environment-variable override: the limit is a config-file knob only.
    """
    merged = read_config_section(SECTION, config_path, project_root=project_root)
    return InboxConfig(max_body_chars=_check_limit(merged.get("max_body_chars")))


def clean_text(text: str, single_line: bool = False) -> str:
    """Drop terminal-control and bidi characters; normalise newlines and tabs."""
    text = _CONTROL.sub(
        "", text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")
    )
    return " ".join(text.split()) if single_line else text


class _Text(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in ("br", "p", "div", "li", "tr", "blockquote"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def plain_text(message: email.message.EmailMessage) -> str:
    """The text/plain body (or text/html converted); attachments are never read.

    ``message`` must be parsed with ``email.policy.default`` (an
    ``EmailMessage``), as ``get_body`` requires.
    """
    part = message.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        text = part.get_content()
    except (LookupError, ValueError):
        text = part.get_payload(decode=True).decode("utf-8", "replace")
    if part.get_content_subtype() == "html":
        parser = _Text()
        parser.feed(text)
        text = "".join(parser.parts)
    return text


def limit_body(body: str, max_body_chars: int | None) -> str:
    """Cut ``body`` to ``max_body_chars`` only when set, and say so.

    The notice names the config key and the original length, so a cut is
    never silent. ``None`` returns the body unchanged.
    """
    limit = _check_limit(max_body_chars)
    if limit is None or len(body) <= limit:
        return body
    return (
        body[:limit].rstrip()
        + f"\n[... truncated: showing the first {limit} of {len(body)} characters"
        f" ({LIMIT_KEY} = {limit})]"
    )


def strip_quoted(
    text: str,
    mailbox: str | None = None,
    *,
    max_body_chars: int | None = None,
) -> str:
    """Keep only the new reply text: cut at the first attribution or quote.

    ``mailbox`` is the agent's own address; a line naming it and ending with a
    colon is treated as an attribution line (the skill passes its sender).
    The body is returned whole unless ``max_body_chars`` is given.
    """
    lines = clean_text(text).split("\n")
    kept = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        joined = " ".join(l.strip() for l in lines[index : index + 3])  # noqa: E741
        if stripped.startswith(">"):
            if kept and any(k.strip() for k in kept):
                break
            continue
        if any(p.search(stripped) for p in _ATTRIBUTION):
            break
        if stripped.startswith("On ") and re.search(r"\bwrote\s*:", joined, re.I):
            break
        if (
            mailbox
            and mailbox.lower() in stripped.lower()
            and stripped.endswith((":", "："))
        ):
            break
        if re.match(r"^(From|差出人)\s*[:：]", stripped) and re.search(
            r"\b(Sent|Date|To|送信日時|日付)\s*[:：]", joined
        ):
            break
        if stripped == "--":
            break
        kept.append(line.rstrip())
    return limit_body("\n".join(kept).strip(), max_body_chars)


def extract_reply_body(
    message: email.message.EmailMessage,
    mailbox: str | None = None,
    *,
    config: InboxConfig | None = None,
    config_path: Path | str | None = None,
) -> str:
    """The printable reply text of ``message``, with the configured limit.

    ``config`` wins; otherwise ``notification.inbox`` is read from the local
    config files (``config_path`` adds one more file on top).
    """
    if config is None:
        config = load_inbox_config(config_path)
    return strip_quoted(
        plain_text(message), mailbox, max_body_chars=config.max_body_chars
    )


# EOF
