#!/usr/bin/env python3
"""File delivered agent notices into subfolders of one parent folder.

Agents email the operator from a shared sender address. The operator keeps
one folder per project under a parent folder of his mailbox and wants each
notice in its folder. A notice is sent by SMTP as before; afterwards this
subpackage moves it, in the *recipient* mailbox, from INBOX into the
subfolder the knob names for its agent or subject:

* :func:`load_filing_config` reads the knob
  (``notification.notice_filing`` in ``~/.scitex/notification/notice-filing.yaml``)
  and :func:`resolve_folder` applies it. Nothing moves unless it is enabled.
* :func:`file_notices` plans the run (dry run by default) and, when applied,
  issues ``UID MOVE`` and nothing else. The guarded client refuses COPY,
  STORE, EXPUNGE, APPEND and every destination other than an existing
  subfolder of the parent; no folder is created; nothing is deleted or sent.
* Only messages whose single From is the notice sender and whose To/Cc
  names the mailbox owner are touched. A message naming a protected address
  (the approval keeper) is never moved.
* A failure leaves the notice in INBOX: delivery never depends on filing.
"""

from ._config import (
    KEEP_IN_INBOX,
    FilingConfig,
    FilingConfigError,
    FilingRule,
    check_folder,
    load_filing_config,
    resolve_folder,
)
from ._file import (
    FiledNotice,
    FilingPlan,
    describe_filing,
    file_notices,
    list_all_folder_names,
    list_filing_folders,
    notice_agent,
    plan_filing,
)
from ._parent import FilingFolders, FilingRefused, find_filing_folders

__all__ = [
    "KEEP_IN_INBOX",
    "FiledNotice",
    "FilingConfig",
    "FilingConfigError",
    "FilingFolders",
    "FilingPlan",
    "FilingRefused",
    "FilingRule",
    "check_folder",
    "describe_filing",
    "file_notices",
    "find_filing_folders",
    "list_all_folder_names",
    "list_filing_folders",
    "load_filing_config",
    "notice_agent",
    "plan_filing",
    "resolve_folder",
]

# EOF
