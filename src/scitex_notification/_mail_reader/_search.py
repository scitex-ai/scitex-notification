#!/usr/bin/env python3
"""Search across folders by date and header text (EXAMINE, SEARCH, BODY.PEEK only)."""

from __future__ import annotations

import datetime as dt
import re
import unicodedata

from ._client import MailReadRefused, require_read_only
from ._decode import HEADER_FIELDS, parse_headers
from ._fetch import (
    bodystructure_attachments,
    bodystructure_of,
    fetch_value,
    flatten_fetch_group,
    group_fetch_response,
)
from ._folders import examine, list_folders, pick_folders

CHUNK = 100
_HEADER_ITEMS = f"(UID FLAGS RFC822.SIZE INTERNALDATE BODYSTRUCTURE BODY.PEEK[HEADER.FIELDS ({' '.join(HEADER_FIELDS)})])"


def fold(text) -> str:
    """Normalise for 'contains' matching: NFKC, case-folded, no whitespace."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text or ""))).casefold()


def parse_when(value, *, end: bool = False) -> dt.datetime | None:
    """'YYYY-MM-DD' (local midnight; end of day with ``end``), ISO time, or datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, dt.datetime):
        when = value
    else:
        text = str(value).strip()
        try:
            when = dt.datetime.fromisoformat(text)
        except ValueError:
            raise MailReadRefused(f"not a date or ISO time: {text!r}") from None
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) and end:
            when = when + dt.timedelta(days=1)
    if when.tzinfo is None:
        when = when.astimezone()  # the host's local zone
    return when


def resolve_window(since=None, days=None, until=None):
    """(since, until) as aware datetimes; default the last 7 days."""
    start = parse_when(since)
    stop = parse_when(until, end=True)
    if start is None:
        span = 7 if days is None else float(days)
        start = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=span)
    return start, stop


def _imap_date(when: dt.datetime) -> str:
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    return f"{when.day:02d}-{months[when.month - 1]}-{when.year}"


def search_uids(client, start=None, stop=None) -> list[int]:
    """UID SEARCH by date (one day of slack each side; exact filter happens later)."""
    criteria = []
    if start is not None:
        criteria += ["SINCE", _imap_date(start - dt.timedelta(days=1))]
    if stop is not None:
        criteria += ["BEFORE", _imap_date(stop + dt.timedelta(days=1))]
    status, data = client.uid("SEARCH", *(criteria or ["ALL"]))
    if status != "OK":
        raise MailReadRefused("the server refused UID SEARCH")
    words = b" ".join(d for d in data if isinstance(d, bytes)).split()
    return sorted(int(w) for w in words if w.isdigit())


def fetch_flags(client, uids) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    uids = sorted(uids)
    for i in range(0, len(uids), 500):
        chunk = ",".join(str(u) for u in uids[i : i + 500])
        status, data = client.uid("FETCH", chunk, "(UID FLAGS)")
        if status != "OK":
            raise MailReadRefused("the server refused FETCH FLAGS")
        for group in group_fetch_response(data):
            meta, _ = flatten_fetch_group(group)
            uid = fetch_value(meta, "UID")
            if uid is not None:
                out[uid] = fetch_value(meta, "FLAGS") or []
    return out


def check_seen_unchanged(before: dict, after: dict) -> None:
    """Raise if any message's \\Seen flag differs; reading must never mark mail read."""
    moved = [
        u
        for u in before
        if ("\\Seen" in before[u]) != ("\\Seen" in after.get(u, before[u]))
    ]
    if moved:
        raise MailReadRefused(f"\\Seen changed on UIDs {moved}; stop and report this")


def fetch_summaries(client, folder: dict, uidvalidity, uids) -> list[dict]:
    """Header summaries (and declared attachments) for ``uids`` of the open folder."""
    out = []
    for i in range(0, len(uids), CHUNK):
        chunk = ",".join(str(u) for u in uids[i : i + CHUNK])
        status, data = client.uid("FETCH", chunk, _HEADER_ITEMS)
        if status != "OK":
            raise MailReadRefused("the server refused FETCH")
        for group in group_fetch_response(data):
            meta, sections = flatten_fetch_group(group)
            uid = fetch_value(meta, "UID")
            if uid is None:
                continue
            header = next(
                (v for k, v in sections.items() if k.startswith("HEADER")), b""
            )
            flags = fetch_value(meta, "FLAGS") or []
            out.append(
                {
                    "folder": folder["display"],
                    "folder_raw": folder["name"],
                    "uidvalidity": uidvalidity,
                    "uid": uid,
                    **parse_headers(header),
                    "internaldate": fetch_value(meta, "INTERNALDATE"),
                    "size": fetch_value(meta, "RFC822.SIZE"),
                    "seen": "\\Seen" in flags,
                    "flags": flags,
                    "attachments": bodystructure_attachments(bodystructure_of(meta)),
                }
            )
    return out


def _addr_text(entries) -> str:
    return " ".join(f"{e['name']} {e['address']}" for e in entries)


def matches(
    message: dict, start=None, stop=None, from_=None, to=None, subject=None
) -> bool:
    """Date window and any-of 'contains' filters (NFKC, case- and space-insensitive)."""
    when = message.get("date")
    if when and (start or stop):
        moment = dt.datetime.fromisoformat(when)
        if start and moment < start:
            return False
        if stop and moment >= stop:
            return False
    checks = (
        (from_, _addr_text(message["from"])),
        (to, _addr_text(message["to"] + message["cc"])),
        (subject, message["subject"]),
    )
    for wanted, haystack in checks:
        if wanted:
            hay = fold(haystack)
            if not any(fold(w) in hay for w in wanted):
                return False
    return True


def _as_list(value):
    if value is None or value == "":
        return []
    return [value] if isinstance(value, str) else [v for v in value if v]


def search_mail(
    client,
    folders=None,
    since=None,
    days=None,
    until=None,
    from_=None,
    to=None,
    subject=None,
    include_junk: bool = False,
    limit_per_folder: int = 300,
) -> dict:
    """Messages across folders matching a date window and header filters.

    ``folders``: names / display names / roles (``\\Sent``); default every
    selectable folder except Junk. ``from_``, ``to`` (To or Cc) and
    ``subject`` take one string or a list (any matches). Only headers and
    BODYSTRUCTURE are read (``BODY.PEEK``); every message's ``\\Seen`` flag
    is compared before and after, and a change raises.
    """
    require_read_only(client)
    start, stop = resolve_window(since, days, until)
    chosen = pick_folders(list_folders(client), folders, include_junk)
    from_, to, subject = _as_list(from_), _as_list(to), _as_list(subject)
    found, searched = [], []
    for folder in chosen:
        uidvalidity = examine(client, folder)
        uids = search_uids(client, start, stop)[-int(limit_per_folder) :]
        searched.append({"folder": folder["display"], "candidates": len(uids)})
        if not uids:
            continue
        before = fetch_flags(client, uids)
        summaries = fetch_summaries(client, folder, uidvalidity, uids)
        check_seen_unchanged(before, fetch_flags(client, uids))
        found += [m for m in summaries if matches(m, start, stop, from_, to, subject)]
    found.sort(key=lambda m: m.get("date") or "")
    return {
        "window": {
            "since": start.isoformat(),
            "until": stop.isoformat() if stop else None,
        },
        "folders_searched": searched,
        "count": len(found),
        "messages": found,
        "seen_unchanged": True,
    }


# EOF
