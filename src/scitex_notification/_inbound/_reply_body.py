#!/usr/bin/env python3
"""The new text of an operator's reply: every line he wrote, quotes cut.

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
from ._quotes import own_lines

#: Keys live under ``notification.inbox`` in config.yaml.
SECTION = "inbox"
#: The config key, spelled out in the truncation notice.
LIMIT_KEY = "notification.inbox.max_body_chars"

# Terminal-control and bidi characters; reply text is untrusted.
_CONTROL = re.compile(
    r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]"
)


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
    text = re.sub("[\u2028\u2029]", " ", text)  # line breaks to some readers only
    text = _CONTROL.sub(
        "", text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")
    )
    return " ".join(text.split()) if single_line else text


class _Text(html.parser.HTMLParser):
    """HTML as text; the lines of a <blockquote> get the "> " of a plain mail."""

    def __init__(self):
        super().__init__()
        self.lines, self.skip = [[0, ""]], 0
        self.quotes = []  # one entry per open <blockquote>: is it a quotation?

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in ("br", "p", "div", "li", "tr", "blockquote"):
            self._add("\n")
        if tag == "blockquote":
            given = {name: value or "" for name, value in attrs}
            # Gmail's "indent" button also makes a blockquote, without a border.
            indent = "border:none" in given.get("style", "").replace(" ", "").lower()
            cited = any(given.get(name) for name in ("type", "cite", "class"))
            self.quotes.append(cited or not indent)

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
        elif tag == "blockquote" and self.quotes:
            self._add("\n")
            self.quotes.pop()

    def handle_data(self, data):
        if not self.skip:
            self._add(data)

    def _add(self, data):
        for number, words in enumerate(data.split("\n")):
            if number:
                self.lines.append([0, ""])
            if words.strip():
                self.lines[-1][0] = sum(self.quotes)
            self.lines[-1][1] += words

    def text(self):
        return "\n".join(
            ">" * depth + " " + words if depth else words for depth, words in self.lines
        )


def plain_text(message: email.message.EmailMessage) -> str:
    """The text/plain body (or text/html converted); attachments are never read.

    In converted HTML the lines of a ``<blockquote>`` start with ``> ``.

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
        parser.close()
        text = parser.text()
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
    """Every line he wrote, above, between and below the quoted lines.

    Only what the mail itself marks as old is left out, and the last lines say how
    much: quoted lines (``>``), except the one directly above each answer, shortened
    to 100 characters; and a forwarded mail, which may hold a password. The line that
    introduces a quote ("On ... wrote:") is shown as ``[above the quote: ...]``. Where only a head without
    ``>`` (Outlook) hints at an old mail, everything is shown, and a line above
    that head says that the border is uncertain.

    ``mailbox`` is the agent's own address; it can stand for the
    name in the line above a quote (the skill passes its sender).
    The body is returned whole unless ``max_body_chars`` is given.
    """
    kept, quoted, forwarded = own_lines(clean_text(text).split("\n"), mailbox)
    # Mail delivery knows these lines by their beginnings: do not change them.
    parts = [limit_body("\n".join(kept).strip(), max_body_chars)]
    if quoted:
        parts.append(
            f"[{_lines(quoted)} marked as quoted; only the one above an answer is shown]"
        )
    if forwarded:
        parts.append(f"[a forwarded mail was not shown ({_lines(forwarded)})]")
    return "\n".join(part for part in parts if part)


def _lines(count: int) -> str:
    return "1 line" if count == 1 else f"{count} lines"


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
