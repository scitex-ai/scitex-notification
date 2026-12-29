#!/usr/bin/env python3
"""Place email drafts in a mailbox's Drafts folder; never send.

An agent prepares a reply; the mailbox owner reviews and sends it himself
from his own mail app. This subpackage only places drafts:

* :func:`build_draft` builds an RFC 5322 message with the package's MIME
  builder (plain text, optional HTML, inline images, attached PDFs) and a
  ``X-SciTeX-Draft-Id`` header. ``to`` and ``cc`` take ``addr@host`` or
  ``Name <addr@host>``; each is written as a real RFC 5322 mailbox (a
  non-ASCII name RFC 2047 encoded), and input without a valid address is
  refused.
* :func:`put_draft` IMAP-APPENDs it to the folder the server marks
  ``\\Drafts`` (RFC 6154 SPECIAL-USE; else one unique well-known name),
  flagged ``\\Draft``. The guarded client allows exactly that one APPEND
  into that folder; STORE, COPY, MOVE, EXPUNGE, SELECT, CLOSE, DELETE and
  APPEND anywhere else stay refused before they reach the wire. There is
  no SMTP path. Each append is logged (UID, SHA-256 of the Message-ID,
  time) to a 0600 file.
  Before that it searches Sent, Trash and the drafts folders, 90 days
  back, for every recipient: the same mail is refused, and any other mail
  found has to be looked at first (:class:`MailsFound`).
* :func:`list_drafts` lists, read-only, the drafts this tool placed, so
  agents can avoid duplicates, and the drafts the owner scheduled with the
  Thunderbird Send Later add-on (``send_later``), in Drafts or in its Send
  Later subfolder, so agents leave them alone.
* :func:`show_draft` reads one draft of those two folders (headers and
  text body, ``BODY.PEEK``), so its wording can be checked before it is
  sent. No other folder can be read with it.
* :func:`trash_drafts` moves named drafts of those two folders to the
  server's Trash folder (``UID MOVE``; never a folder-wide EXPUNGE, never
  anything removed from Trash). A dry run unless ``apply=True``.
* :func:`set_draft_cc` sets the Cc header of one existing draft, also one
  scheduled with Send Later: the same bytes with only that header changed
  are appended to the same folder, checked, and the original is then moved
  to Trash. No ``X-Send-Later-*`` header is ever added or changed.
"""

from ._mailbox import (
    DRAFTS_FALLBACK_NAMES,
    DraftRefused,
    find_drafts_mailbox,
    find_drafts_subfolder,
    find_same_named_mailboxes,
)
from ._message import (
    DRAFT_ID_HEADER,
    Draft,
    build_draft,
    check_draft_id,
    parse_recipients,
)
from ._place import (
    DRAFT_FLAGS,
    SEND_LATER_FOLDER,
    PlacedDraft,
    connect_drafts_imap,
    list_drafts,
    put_draft,
    scan_drafts,
    show_draft,
)
from ._same_mail import FoundMail, MailsFound
from ._set_cc import set_draft_cc
from ._splice import splice_cc
from ._to_trash import trash_drafts

__all__ = [
    "DRAFTS_FALLBACK_NAMES",
    "DRAFT_FLAGS",
    "DRAFT_ID_HEADER",
    "Draft",
    "DraftRefused",
    "FoundMail",
    "MailsFound",
    "PlacedDraft",
    "build_draft",
    "check_draft_id",
    "connect_drafts_imap",
    "SEND_LATER_FOLDER",
    "find_drafts_mailbox",
    "find_drafts_subfolder",
    "find_same_named_mailboxes",
    "list_drafts",
    "parse_recipients",
    "put_draft",
    "scan_drafts",
    "set_draft_cc",
    "show_draft",
    "splice_cc",
    "trash_drafts",
]

# EOF
