"""Check newly written draft text without opening or sending mailbox data."""

import re

# Everything below such a line is old mail or a signature. A date line counts only with
# an address: "2027年1月10日 10:00 からの会議：" can be the writer's own words.
_HISTORY = re.compile(
    r"^(?:-{10,}|_{10,}|―{5,}|-----Original)|wrote:$|書きました[:：]$"
    r"|^\d{4}[年/].*@.*[:：]$"
)
_SIGNATURE_TAIL = re.compile(
    r"^(?:(?:株式会社|合同会社).{0,20}|代表取締役.{0,12}|"
    r"(?:電話|TEL|メール|E-?mail)[\s:：　].*|[\w.+-]+@[\w.-]+)$",
    re.IGNORECASE,
)
_MARKUP = re.compile(r"^#{1,6} |\*\*[^*]+\*\*", re.MULTILINE)


def _authored_lines(text):
    lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if _HISTORY.search(line) or line == "--":
            break
        if line and not line.startswith(">"):
            lines.append(line)
    while lines and _SIGNATURE_TAIL.fullmatch(lines[-1]):
        lines.pop()
    return lines


def counted(text: str) -> tuple[int, int]:
    """Characters and lines of the newly written text."""
    lines = _authored_lines(text)
    return len("".join(lines)), len(lines)


def draft_length_problem(
    text: str,
    *,
    max_characters: int,
    max_ascii_characters: int | None = None,
    max_lines: int | None = None,
) -> str | None:
    """Describe the first issue without returning any draft text."""
    lines = _authored_lines(text)
    body = "".join(lines)
    limit = max_characters
    if (
        max_ascii_characters is not None
        and sum(c.isascii() for c in body) > len(body) * 0.8
    ):
        limit = max_ascii_characters
    if len(body) > limit:
        return f"本文は{len(body)}字なので、{limit}字以内に短くしてください。"
    if max_lines is not None and len(lines) > max_lines:
        return f"本文は{len(lines)}行なので、{max_lines}行以内に短くしてください。"
    if _MARKUP.search("\n".join(lines)):
        return "見出しや太字の記号を外し、普通の文にしてください。"
    return None
