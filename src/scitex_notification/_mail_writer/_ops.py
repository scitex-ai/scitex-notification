#!/usr/bin/env python3
"""Move, trash and flag one message; dry run unless ``apply=True``.

Each operation first plans read-only (EXAMINE + header PEEK), returns the
plan when ``apply`` is false, and otherwise performs exactly the planned
command inside a one-shot guard approval, then writes one audit line.
"""

from __future__ import annotations

from .._imap_archiver._guard import quote_mailbox
from .._mail_reader._client import MailReadRefused
from .._mail_reader._folders import examine, find_role, list_folders, resolve_folder
from .._mail_reader._search import fetch_flags, fetch_summaries
from ._audit import check_audit_writable, write_audit
from ._guard import Allowance, check_flag, is_write_guarded


def require_writer(client) -> None:
    if not is_write_guarded(client):
        raise MailReadRefused("writes need the write-guarded IMAP client")


def locate(client, folder: str, uid: int) -> tuple[dict, dict]:
    """(folder record, header summary) of ``uid`` in ``folder``; refuses a missing UID."""
    selectable = [f for f in list_folders(client) if f["selectable"]]
    found = resolve_folder(selectable, str(folder))
    uidvalidity = examine(client, found)
    summaries = fetch_summaries(client, found, uidvalidity, [int(uid)])
    if not summaries:
        raise MailReadRefused(f"no message with UID {uid} in {found['display']!r}")
    return found, summaries[0]


def _identity(summary: dict) -> dict:
    return {
        "uid": summary["uid"],
        "uidvalidity": summary["uidvalidity"],
        "message_id": summary["message_id"],
        "subject": summary["subject"],
        "flags": summary["flags"],
    }


def plan_move_method(capabilities) -> str:
    """``move`` when the server advertises MOVE (RFC 6851), else ``copy``."""
    caps = {str(c).upper() for c in capabilities or ()}
    return "move" if "MOVE" in caps else "copy"


def server_capabilities(client) -> list[str]:
    """Post-login CAPABILITY (MOVE is often advertised only after LOGIN)."""
    status, data = client.capability()
    if status != "OK":
        return list(client.capabilities or ())
    words = b" ".join(d for d in data if isinstance(d, bytes)).decode("ascii", "replace")
    return words.split()


def _select_rw(client, folder: dict) -> None:
    status, _ = client.select(quote_mailbox(folder["name"]))
    if status != "OK":
        raise MailReadRefused(f"cannot open {folder['display']!r} for writing")


def move_mail(
    client, folder, uid, to, apply: bool = False, audit_path=None, op="move"
) -> dict:
    """Move one message to folder ``to`` (name or role such as ``\\Trash``).

    Uses ``UID MOVE``; only when the server lacks MOVE it uses ``UID COPY``
    and reports that the original stays in the source folder (it is never
    flagged ``\\Deleted`` and never expunged).
    """
    require_writer(client)
    source, summary = locate(client, folder, uid)
    selectable = [f for f in list_folders(client) if f["selectable"]]
    target = resolve_folder(selectable, str(to))
    if target["name"] == source["name"]:
        raise MailReadRefused("source and destination are the same folder")
    method = plan_move_method(server_capabilities(client))
    plan = {
        "op": op,
        "folder": source["display"],
        "to": target["display"],
        "method": method,
        **_identity(summary),
    }
    if method == "copy":
        plan["note"] = (
            "server lacks MOVE: the message is COPIED; the original stays in the "
            "source folder (no \\Deleted, no expunge)"
        )
    if not apply:
        return {"dry_run": True, "applied": False, "plan": plan}
    audit = check_audit_writable(audit_path)
    client.approve(
        Allowance(
            kind=method,
            folder=source["name"],
            uids=frozenset({int(uid)}),
            destination=target["name"],
        )
    )
    try:
        _select_rw(client, source)
        status, data = client.uid(
            method.upper(), str(int(uid)), quote_mailbox(target["name"])
        )
    finally:
        client.revoke()
    ok = status == "OK"
    write_audit(
        {
            "op": op,
            "method": method,
            "folder": source["display"],
            "to": target["display"],
            "uid": int(uid),
            "message_id": summary["message_id"],
            "subject": summary["subject"],
            "result": "ok" if ok else f"server said {status}",
        },
        audit,
    )
    if not ok:
        raise MailReadRefused(f"the server refused UID {method.upper()}")
    examine(client, source)
    still_there = int(uid) in fetch_flags(client, [int(uid)])
    return {
        "dry_run": False,
        "applied": True,
        "plan": plan,
        "still_in_source": still_there,
        "audit_log": str(audit),
    }


def trash_mail(client, folder, uid, apply: bool = False, audit_path=None) -> dict:
    """'Delete' = MOVE to the \\Trash special-use folder (never expunge)."""
    require_writer(client)
    trash = find_role(list_folders(client), "\\Trash")
    if trash is None:
        raise MailReadRefused("no \\Trash folder found")
    return move_mail(
        client,
        folder,
        uid,
        trash["name"],
        apply=apply,
        audit_path=audit_path,
        op="trash",
    )


def flag_mail(
    client,
    folder,
    uid,
    set_flags=(),
    clear_flags=(),
    apply: bool = False,
    audit_path=None,
) -> dict:
    """Set and/or clear flags (\\Seen, \\Flagged, \\Answered, keywords); never \\Deleted."""
    require_writer(client)
    to_set = [check_flag(f) for f in set_flags or ()]
    to_clear = [check_flag(f) for f in clear_flags or ()]
    if not (to_set or to_clear):
        raise MailReadRefused("give --set and/or --clear")
    if set(map(str.upper, to_set)) & set(map(str.upper, to_clear)):
        raise MailReadRefused("a flag cannot be both set and cleared")
    source, summary = locate(client, folder, uid)
    plan = {
        "op": "flag",
        "folder": source["display"],
        "set": to_set,
        "clear": to_clear,
        **_identity(summary),
    }
    if not apply:
        return {"dry_run": True, "applied": False, "plan": plan}
    audit = check_audit_writable(audit_path)
    client.approve(
        Allowance(
            kind="flag",
            folder=source["name"],
            uids=frozenset({int(uid)}),
            flags=frozenset(to_set + to_clear),
        )
    )
    statuses = []
    try:
        _select_rw(client, source)
        for mode, flags in (("+FLAGS.SILENT", to_set), ("-FLAGS.SILENT", to_clear)):
            if flags:
                status, _ = client.uid(
                    "STORE", str(int(uid)), mode, "(" + " ".join(flags) + ")"
                )
                statuses.append(status)
    finally:
        client.revoke()
    after = fetch_flags(client, [int(uid)]).get(int(uid), [])
    ok = all(s == "OK" for s in statuses)
    write_audit(
        {
            "op": "flag",
            "folder": source["display"],
            "uid": int(uid),
            "set": to_set,
            "clear": to_clear,
            "message_id": summary["message_id"],
            "subject": summary["subject"],
            "result": "ok" if ok else f"server said {statuses}",
        },
        audit,
    )
    if not ok:
        raise MailReadRefused("the server refused UID STORE")
    return {
        "dry_run": False,
        "applied": True,
        "plan": plan,
        "flags_before": summary["flags"],
        "flags_after": after,
        "audit_log": str(audit),
    }


# EOF
