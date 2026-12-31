#!/usr/bin/env python3
# Timestamp: "2026-03-16 (ywatanabe)"
# File: /home/ywatanabe/proj/scitex-notification/src/scitex_notification/__init__.py

"""SciTeX Notification Module - User alerts and feedback.

Usage:
    import scitex_notification as stxn

    # Simple alert - audio -> emacs -> matplotlib -> playwright -> email
    stxn.alert("2FA required!")

    # Specify backend (no fallback)
    stxn.alert("Error", backend="email")

    # Own fallback list: tried in order, stops at the first success
    stxn.alert("Critical", backend=["email", "audio"])

    # Named backend first, then the default order
    stxn.alert("Important", backend="email", fallback=True)

    # Make a phone call via Twilio
    stxn.call("Critical alert!")

    # Send an SMS via Twilio
    stxn.sms("Build done!")

Environment Variables:
    SCITEX_NOTIFICATION_DEFAULT_BACKEND: any backend name; tried first (audio)
    SCITEX_NOTIFICATION_ENV_SRC: path to .env file to auto-load on import
"""

from __future__ import annotations

import asyncio
import os
from typing import Optional, Union

import scitex_logging as _slogging

from ._env_loader import load_scitex_notification_env as _load_env

_load_env()  # must run before the backend imports below

from ._agent_notices import (  # noqa: E402
    build_agent_notice,
    deliver_agent_notice,
)
from ._attachments import (  # noqa: E402
    MAX_ATTACHMENT_BYTES,
    MAX_ATTACHMENTS,
    MAX_TOTAL_ATTACHMENT_BYTES,
    Attachment,
    AttachmentError,
    check_attachments,
    load_attachment,
    make_attachment,
)
from ._backends import NotifyLevel as _AlertLevel  # noqa: E402
from ._backends import available_backends as _available_backends  # noqa: E402
from ._backends import get_backend as _get_backend  # noqa: E402
from ._backends import send_email  # noqa: E402
from ._backends._reply_threading import (  # noqa: E402
    reply_headers,
    reply_subject,
    strip_reply_prefix,
    thread_references,
)
from ._calendar import (  # noqa: E402
    CalendarError,
    CalendarInputError,
    add_milestone,
    authorize_calendar,
    build_milestone_event,
    edit_milestone,
    list_calendars,
    list_events,
    load_credentials,
    remove_milestone,
)
from ._documents import (  # noqa: E402
    CoverSheet,
    DocumentError,
    FaxNumberError,
    get_document_status,
    list_document_jobs,
    parse_fax_number,
    receive_documents,
    send_document,
    send_fax,
)
from ._html_part import (  # noqa: E402
    local_path_map,
    map_posix_path,
    win_path_link,
)
from ._html_part._path_advice import NoticeWarning, notice_warnings  # noqa: E402
from ._imap_archiver import (  # noqa: E402
    ArchivePlan,
    ArchiveRefused,
    GuardedIMAP4_SSL,
    archive_processed,
    check_imap_command,
    describe_plan,
)
from ._imap_drafts import (  # noqa: E402
    DRAFT_ID_HEADER,
    Draft,
    DraftRefused,
    PlacedDraft,
    build_draft,
    connect_drafts_imap,
    list_drafts,
    put_draft,
    scan_drafts,
    set_draft_cc,
    show_draft,
    trash_drafts,
)
from ._inbound import (  # noqa: E402
    MessageImage,
    RemoteImageRefused,
    extract_message_images,
    fetch_remote_image,
)
from ._inbox_watch import (  # noqa: E402
    AgentInboxWatchConfig,
    agent_inbox_cron_line,
    check_agent_inbox,
    load_agent_inbox_watch_config,
)
from ._local_config import (  # noqa: E402
    AgentUpdateConfig,
    load_agent_update_config,
)
from ._notice_filing import (  # noqa: E402
    FilingConfig,
    FilingConfigError,
    FilingPlan,
    FilingRefused,
    file_notices,
    list_filing_folders,
    load_filing_config,
    resolve_folder,
)
from ._notify_legacy import notify, send_gmail  # noqa: E402
from ._profiles import Profile, ProfileError, get_profile, send_with_profile  # noqa: E402
from ._rate_limit import RateLimiter  # noqa: E402
from ._templates import (  # noqa: E402
    MessageFormatError,
    list_templates,
    load_message_data,
    register_template,
    render_message_html,
    render_template,
    validate_message,
)

try:
    from importlib.metadata import PackageNotFoundError
    from importlib.metadata import version as _v

    try:
        __version__ = _v("scitex-notification")
    except PackageNotFoundError:
        __version__ = "0.0.0+local"
    del _v, PackageNotFoundError
except ImportError:  # pragma: no cover — only on ancient Pythons
    __version__ = "0.0.0+local"
__all__ = [
    "CoverSheet",
    "DocumentError",
    "FaxNumberError",
    "get_document_status",
    "list_document_jobs",
    "parse_fax_number",
    "receive_documents",
    "send_document",
    "send_fax",
    "Attachment",
    "AttachmentError",
    "MAX_ATTACHMENTS",
    "MAX_ATTACHMENT_BYTES",
    "MAX_TOTAL_ATTACHMENT_BYTES",
    "check_attachments",
    "load_attachment",
    "make_attachment",
    "CalendarError",
    "CalendarInputError",
    "AgentUpdateConfig",
    "AgentInboxWatchConfig",
    "ArchivePlan",
    "ArchiveRefused",
    "GuardedIMAP4_SSL",
    "archive_processed",
    "check_imap_command",
    "describe_plan",
    "FilingConfig",
    "FilingConfigError",
    "FilingPlan",
    "FilingRefused",
    "file_notices",
    "list_filing_folders",
    "load_filing_config",
    "resolve_folder",
    "DRAFT_ID_HEADER",
    "Draft",
    "DraftRefused",
    "PlacedDraft",
    "build_draft",
    "connect_drafts_imap",
    "list_drafts",
    "scan_drafts",
    "show_draft",
    "put_draft",
    "set_draft_cc",
    "trash_drafts",
    "add_milestone",
    "edit_milestone",
    "remove_milestone",
    "authorize_calendar",
    "agent_inbox_cron_line",
    "build_agent_notice",
    "build_milestone_event",
    "check_agent_inbox",
    "deliver_agent_notice",
    "list_calendars",
    "list_events",
    "load_agent_update_config",
    "load_agent_inbox_watch_config",
    "load_credentials",
    "MessageFormatError",
    "Profile",
    "ProfileError",
    "RateLimiter",
    "get_profile",
    "list_templates",
    "load_message_data",
    "register_template",
    "render_message_html",
    "render_template",
    "send_with_profile",
    "validate_message",
    "win_path_link",
    "local_path_map",
    "NoticeWarning",
    "notice_warnings",
    "map_posix_path",
    "MessageImage",
    "RemoteImageRefused",
    "extract_message_images",
    "fetch_remote_image",
    "reply_headers",
    "reply_subject",
    "strip_reply_prefix",
    "thread_references",
    "alert",
    "alert_async",
    "available_backends",
    "call",
    "call_async",
    "notify",
    "send_email",
    "send_gmail",
    "sms",
    "sms_async",
    "__version__",
]

_log = _slogging.getLogger(__name__)

# Default fallback priority order
DEFAULT_FALLBACK_ORDER = [
    "audio",  # 1st: TTS audio (non-blocking, immediate)
    "emacs",  # 2nd: Emacs minibuffer (if in Emacs)
    "matplotlib",  # 3rd: Visual popup
    "playwright",  # 4th: Browser popup
    "email",  # 5th: Email (slowest, most reliable)
]


def available_backends() -> list[str]:
    """Return list of available alert backends."""
    return _available_backends()


async def alert_async(
    message: str,
    title: Optional[str] = None,
    backend: Optional[Union[str, list[str]]] = None,
    level: str = "info",
    fallback: Optional[bool] = None,
    **kwargs,
) -> bool:
    """Send alert asynchronously.

    Parameters
    ----------
    message : str
        Alert message
    title : str, optional
        Alert title
    backend : str or list[str], optional
        Backend(s) to use. If None, walks the default fallback priority order.
        A list is tried in order until ONE backend succeeds; it does not send
        on every backend.
        If a single backend name is given, ONLY that backend is used (no
        silent substitution) unless ``fallback=True`` is passed explicitly.
    level : str
        Alert level: info, warning, error, critical
    fallback : bool, optional
        Controls whether other backends are tried after the requested one(s).
        If left as ``None`` (default), it resolves to ``backend is None`` —
        i.e. an EXPLICIT backend request fails loud rather than silently
        falling through to another channel (no-silent-fallbacks policy). Pass
        ``True`` to opt back into fallback for an explicit backend, or
        ``False`` to forbid it even when ``backend is None``.

    Returns
    -------
    bool
        True if one backend delivered the alert. False if none did; the
        reason per backend is logged as a warning.

    Raises
    ------
    ValueError
        If a single explicit backend is requested with fallback disabled and
        that backend is not currently available — the caller asked for a
        specific channel that cannot fire, so we fail loud instead of
        returning a quiet ``False`` that looks like a transient send failure.
    RuntimeError
        If that single explicit backend is available but its send fails.
    """
    try:
        lvl = _AlertLevel(level.lower())
    except ValueError:
        lvl = _AlertLevel.INFO

    # Resolve the fallback default: an explicit backend must not silently
    # substitute. Only auto-fall-through when no backend was named.
    if fallback is None:
        fallback = backend is None

    # Determine backends to try
    if backend is None:
        # No backend specified: use fallback priority
        default = os.getenv("SCITEX_NOTIFICATION_DEFAULT_BACKEND", "audio")
        if fallback:
            # Start with default, then try others in priority order
            backends = [default] + [b for b in DEFAULT_FALLBACK_ORDER if b != default]
        else:
            backends = [default]
    else:
        # Backend specified: use exactly it. Append fallbacks ONLY if the
        # caller explicitly opted in via fallback=True.
        backends = [backend] if isinstance(backend, str) else list(backend)
        if fallback and len(backends) == 1:
            # Add fallback backends after the specified one
            backends = backends + [
                b for b in DEFAULT_FALLBACK_ORDER if b not in backends
            ]

    # Fail loud: a single explicit backend with no fallback that isn't
    # available is a request we cannot honour. Don't pretend it was a normal
    # send failure (which the caller might retry) — say what's wrong.
    available = _available_backends()
    explicit_single = backend is not None and not fallback and len(backends) == 1
    if explicit_single and backends[0] not in available:
        raise ValueError(
            f"Notification backend {backends[0]!r} was requested but is not "
            f"available. Available backends: {available or '(none)'}. "
            f"Install/configure it, or omit --backend to use the fallback "
            f"chain."
        )

    # Try backends until one succeeds.
    last_error: Optional[str] = None
    failures: list[str] = []
    for name in backends:
        if name not in available:
            failures.append(f"{name}: not available")
            continue
        try:
            b = _get_backend(name)
            result = await b.send(message, title=title, level=lvl, **kwargs)
            if result.success:
                return True
            last_error = result.error or last_error
            failures.append(f"{name}: {result.error}")
        except Exception as e:
            last_error = str(e)
            failures.append(f"{name}: {e}")

    # Fail loud for the explicit single-backend case: the one channel the
    # caller demanded tried and failed — surface its error rather than a
    # silent False.
    if explicit_single and last_error:
        raise RuntimeError(f"Notification backend {backends[0]!r} failed: {last_error}")

    _log.warning(f"Alert not delivered: {'; '.join(failures)}")
    return False


def alert(
    message: str,
    title: Optional[str] = None,
    backend: Optional[Union[str, list[str]]] = None,
    level: str = "info",
    fallback: Optional[bool] = None,
    **kwargs,
) -> bool:
    """Send alert synchronously.

    Parameters
    ----------
    message : str
        Alert message
    title : str, optional
        Alert title
    backend : str or list[str], optional
        Backend(s) to use. If None, walks the fallback priority order. A
        list is tried in order until one backend succeeds. A
        single explicit backend is used on its own (no silent substitution)
        unless ``fallback=True`` is passed.
    level : str
        Alert level: info, warning, error, critical
    fallback : bool, optional
        If None (default) resolves to ``backend is None`` — an explicit
        backend never silently falls back. See :func:`alert_async`.

    Returns
    -------
    bool
        True if one backend delivered the alert.

    Raises
    ------
    ValueError / RuntimeError
        When a single explicit backend (fallback disabled) is unavailable or
        fails — see :func:`alert_async`. The fallback path (``backend=None``)
        still returns ``False`` on total failure.

    Fallback Order
    --------------
    1. audio      - TTS (fast, non-blocking)
    2. emacs      - Minibuffer message
    3. matplotlib - Visual popup
    4. playwright - Browser popup
    5. email      - Email (slowest)
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(
            alert_async(message, title, backend, level, fallback, **kwargs)
        )

    # Outside the ``try``: a RuntimeError raised by the backend must reach the
    # caller, not be read as "no running loop".
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor() as executor:
        future = executor.submit(
            asyncio.run,
            alert_async(message, title, backend, level, fallback, **kwargs),
        )
        return future.result(timeout=30)


def call(
    message: str,
    title: Optional[str] = None,
    level: str = "info",
    to_number: Optional[str] = None,
    **kwargs,
) -> bool:
    """Make a phone call via Twilio.

    Convenience wrapper for alert(backend="twilio").
    """
    return alert(
        message,
        title=title,
        backend="twilio",
        level=level,
        fallback=False,
        to_number=to_number,
        **kwargs,
    )


async def call_async(
    message: str,
    title: Optional[str] = None,
    level: str = "info",
    to_number: Optional[str] = None,
    **kwargs,
) -> bool:
    """Make a phone call via Twilio (async)."""
    return await alert_async(
        message,
        title=title,
        backend="twilio",
        level=level,
        fallback=False,
        to_number=to_number,
        **kwargs,
    )


async def sms_async(
    message: str,
    title: Optional[str] = None,
    to_number: Optional[str] = None,
    **kwargs,
) -> bool:
    """Send an SMS via Twilio (async).

    Parameters
    ----------
    message : str
        SMS body text
    title : str, optional
        Prepended to message if provided
    to_number : str, optional
        Override SCITEX_NOTIFICATION_TWILIO_TO

    Returns
    -------
    bool
        True if SMS sent successfully
    """
    from ._backends._twilio import send_sms as _send_sms

    result = await _send_sms(
        message,
        title=title,
        to_number=to_number,
        **kwargs,
    )
    return result.success


def sms(
    message: str,
    title: Optional[str] = None,
    to_number: Optional[str] = None,
    **kwargs,
) -> bool:
    """Send an SMS via Twilio.

    Parameters
    ----------
    message : str
        SMS body text
    title : str, optional
        Prepended to message if provided
    to_number : str, optional
        Override SCITEX_NOTIFICATION_TWILIO_TO

    Returns
    -------
    bool
        True if SMS sent successfully
    """
    try:
        asyncio.get_running_loop()
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor() as executor:
            future = executor.submit(
                asyncio.run,
                sms_async(message, title, to_number, **kwargs),
            )
            return future.result(timeout=30)
    except RuntimeError:
        return asyncio.run(sms_async(message, title, to_number, **kwargs))


# Apply @supports_return_as decorator if scitex_dev is available
try:
    from scitex_dev.decorators import supports_return_as as _supports_return_as

    alert = _supports_return_as(alert)
    call = _supports_return_as(call)
    sms = _supports_return_as(sms)
except ImportError:
    pass


# EOF
