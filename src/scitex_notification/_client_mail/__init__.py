#!/usr/bin/env python3
"""Read one client's mails about one case from a mailbox, and nothing else.

Which mails belong to a case is written in a setting file the caller cannot
change; the caller names only the case and a mail's number. Every folder is
opened with EXAMINE and read with BODY.PEEK through the guarded IMAP client,
which refuses each command that would change something.

The agent's name is a statement of the caller, not a proof. What limits a
caller is the setting file and the launcher that holds the mailbox password.
"""

from ._auth import PLACES, AuthResult, MailServer, read_auth
from ._content import ReceivedFile, body_text, parse_message, received_files, save_files
from ._redact import HIDDEN, hide_passwords
from ._scan import CaseMail, ReadRefused, Scan, fetch_message, pick, scan_case
from ._server_check import count_server_results, describe_server_result
from ._settings import ClientCase, SettingsRefused, load_case
from ._show import (
    file_line,
    frame,
    list_data,
    list_lines,
    log_list,
    log_read,
    read_lines,
)

__all__ = [
    "AuthResult",
    "CaseMail",
    "ClientCase",
    "HIDDEN",
    "MailServer",
    "PLACES",
    "ReadRefused",
    "ReceivedFile",
    "Scan",
    "SettingsRefused",
    "body_text",
    "count_server_results",
    "describe_server_result",
    "fetch_message",
    "file_line",
    "frame",
    "hide_passwords",
    "list_data",
    "list_lines",
    "load_case",
    "log_list",
    "log_read",
    "parse_message",
    "pick",
    "read_auth",
    "read_lines",
    "received_files",
    "save_files",
    "scan_case",
]

# EOF
