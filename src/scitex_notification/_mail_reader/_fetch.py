#!/usr/bin/env python3
"""FETCH responses and BODYSTRUCTURE -> metadata and declared attachments (pure parsing)."""

from __future__ import annotations

import re
import urllib.parse

from ._decode import decode_header_text

_GROUP_START = re.compile(rb"^\d+ \(")


def group_fetch_response(data) -> list[list]:
    """Split imaplib FETCH data into one list of pieces per message."""
    groups: list[list] = []
    for piece in data or []:
        head = piece[0] if isinstance(piece, tuple) else piece
        if not isinstance(head, (bytes, bytearray)):
            continue
        if _GROUP_START.match(bytes(head)) or not groups:
            groups.append([])
        groups[-1].append(piece)
    return groups


def flatten_fetch_group(pieces) -> tuple[bytes, dict[str, bytes]]:
    """One message's pieces -> (metadata text, {section: literal}).

    Literals that belong to ``BODY[...]`` sections are returned separately;
    any other literal (e.g. a non-ASCII filename inside BODYSTRUCTURE) is
    inlined as a quoted string, so the metadata parses as one s-expression.
    """
    meta = b""
    sections: dict[str, bytes] = {}
    for piece in pieces:
        if isinstance(piece, tuple):
            prefix, literal = bytes(piece[0]), bytes(piece[1] or b"")
            stripped = re.sub(rb"\{\d+\}\s*$", b"", prefix)
            section = re.search(rb"BODY\[([^\]]*)\](?:<\d+>)?\s*$", stripped)
            if section:
                sections[section.group(1).decode("ascii", "replace").upper()] = literal
                meta += stripped + b'""'
            else:
                meta += (
                    stripped
                    + b'"'
                    + literal.replace(b"\\", b"\\\\").replace(b'"', b'\\"')
                    + b'"'
                )
        else:
            meta += bytes(piece)
    return meta, sections


def fetch_value(meta: bytes, key: str):
    """UID / RFC822.SIZE -> int; FLAGS -> list[str]; INTERNALDATE -> str."""
    if key in ("UID", "RFC822.SIZE"):
        match = re.search(rb"\b" + re.escape(key.encode()) + rb" (\d+)", meta)
        return int(match.group(1)) if match else None
    if key == "FLAGS":
        match = re.search(rb"\bFLAGS \(([^)]*)\)", meta)
        return (
            [f.decode("ascii", "replace") for f in match.group(1).split()]
            if match
            else None
        )
    if key == "INTERNALDATE":
        match = re.search(rb'\bINTERNALDATE "([^"]*)"', meta)
        return match.group(1).decode("ascii", "replace") if match else None
    raise KeyError(key)


def parse_sexp(data: bytes, start: int = 0):
    """Parse the parenthesised list beginning at or after ``start``."""
    tokens = re.finditer(rb'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+', data[start:])
    stack: list = []
    cur: list = []
    started = False
    for match in tokens:
        tok = match.group(0)
        if tok == b"(":
            stack.append(cur)
            cur = []
            started = True
        elif not started:
            continue
        elif tok == b")":
            done, cur = cur, stack.pop()
            cur.append(done)
            if not stack:
                return cur[0]
        elif tok.startswith(b'"'):
            cur.append(re.sub(rb"\\(.)", rb"\1", tok[1:-1]).decode("utf-8", "replace"))
        elif tok.upper() == b"NIL":
            cur.append(None)
        else:
            cur.append(tok.decode("utf-8", "replace"))
    return None


def bodystructure_of(meta: bytes):
    index = meta.upper().find(b"BODYSTRUCTURE")
    if index < 0:
        return None
    return parse_sexp(meta, index + len(b"BODYSTRUCTURE"))


def _params(value) -> dict:
    if not isinstance(value, list):
        return {}
    pairs = [x for x in value if isinstance(x, str) or x is None]
    return {
        str(pairs[i]).lower(): pairs[i + 1] or ""
        for i in range(0, len(pairs) - 1, 2)
        if pairs[i]
    }


def decode_param(params: dict, key: str) -> str:
    """RFC 2047 or RFC 2231 (``key*`` / ``key*0*``) parameter value -> text."""
    if params.get(key):
        return decode_header_text(params[key])
    parts = sorted(
        (k for k in params if re.fullmatch(rf"{key}\*(\d+\*?)?", k)),
        key=lambda k: int(re.sub(r"\D", "", k) or 0),
    )
    if not parts:
        return ""
    if parts[0].endswith("*"):
        joined = "".join(params[k] for k in parts)
        charset, _, rest = joined.partition("'")
        _, _, encoded = rest.partition("'")
        try:
            return urllib.parse.unquote(
                encoded, encoding=charset or "utf-8", errors="replace"
            )
        except LookupError:
            return urllib.parse.unquote(encoded, errors="replace")
    return "".join(params[k] for k in parts)


def bodystructure_attachments(structure) -> list[dict]:
    """Declared attachments (name, type, encoded size) from BODYSTRUCTURE; nothing decoded."""
    found: list[dict] = []

    def walk(node):
        if not isinstance(node, list) or not node:
            return
        if isinstance(
            node[0], list
        ):  # multipart: children, then subtype and extensions
            for child in node:
                if not isinstance(child, list):
                    break
                walk(child)
            return
        ctype = f"{str(node[0] or '').lower()}/{str(node[1] or '').lower()}"
        params = _params(node[2]) if len(node) > 2 else {}
        size = int(node[6]) if len(node) > 6 and str(node[6] or "").isdigit() else None
        disp, dparams = "", {}
        for ext in node[7:]:
            if (
                isinstance(ext, list)
                and ext
                and isinstance(ext[0], str)
                and ext[0].lower()
                in (
                    "attachment",
                    "inline",
                )
            ):
                disp = ext[0].lower()
                dparams = _params(ext[1]) if len(ext) > 1 else {}
                break
        if ctype == "message/rfc822" and disp != "attachment" and len(node) > 8:
            walk(node[8])
            return
        name = decode_param(dparams, "filename") or decode_param(params, "name")
        if (
            disp == "attachment"
            or (name and not ctype.startswith("text/"))
            or (name and disp == "inline" and not ctype.startswith("text/plain"))
        ):
            found.append(
                {"filename": name[:200], "content_type": ctype, "size_encoded": size}
            )

    walk(structure)
    return found


# EOF
