#!/usr/bin/env python3
"""Document transport profiles from the user's own config and environment.

Profiles live in the SciTeX notification config (project
``<project>/.scitex/notification/config.yaml`` over user
``~/.scitex/notification/config.yaml``; see :mod:`.._local_config`)::

    notification:
      documents:
        profile: default             # used when no profile is named
        default_profiles: {fax: office-fax}   # used for transport="fax"
        profiles:
          default: {transport: pdf, backend: dry-run}
          office-fax:
            transport: fax
            backend: http
            provider: sinch
            sender_number: "+81312345678"
            provider_settings:
              project_id: "..."
              key_id: "..."
              key_secret_file: ~/.scitex/notification/secrets/sinch.key

Every key can be overridden by ``SCITEX_NOTIFICATION_DOCUMENT_<NAME>_<KEY>``
and provider settings by ``..._<NAME>_PROVIDER_<KEY>``; the profile used
when none is named by ``SCITEX_NOTIFICATION_DOCUMENT_PROFILE``.

Secrets (provider settings named ``*secret``, ``*password``, ``*token`` or
``*key``) are never read from a config file, which may be committed: give
them in the environment, as ``<name>_file`` (a 0600 file) or ``<name>_gpg``
(gpg ciphertext, decrypted in memory). With nothing configured, ``default``
is a ``pdf`` dry run and ``transport="fax"`` a ``fax`` dry run.

Backends: ``pdf`` -> ``dry-run`` | ``email`` | ``drop``;
``fax`` -> ``dry-run`` | ``email-gateway`` | ``http``.
Job records, rendered PDFs, received documents and the audit log live under
``$SCITEX_NOTIFICATION_DOCUMENTS_DIR`` or
``$SCITEX_DIR/notification/runtime/documents``.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional

from .._local_config import read_config_section
from .._profiles import ProfileError, _decrypt_password_gpg, _read_password_file
from ._numbers import NUMBER_FORMATS, FaxNumberError, parse_fax_number
from ._types import TRANSPORTS, DocumentError

__all__ = [
    "BACKENDS_BY_TRANSPORT",
    "TransportProfile",
    "default_documents_dir",
    "get_transport_profile",
]

ENV_PREFIX = "SCITEX_NOTIFICATION_DOCUMENT_"
BACKENDS_BY_TRANSPORT = {
    "pdf": ("dry-run", "email", "drop"),
    "fax": ("dry-run", "email-gateway", "http"),
}
_SECRET = re.compile(r"(secret|password|token|key)$")
_DOMAIN = re.compile(r"^(?=.{1,253}$)([A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,63}$")


def default_documents_dir() -> Path:
    explicit = os.environ.get("SCITEX_NOTIFICATION_DOCUMENTS_DIR")
    if explicit:
        return Path(explicit).expanduser()
    root = Path(os.environ.get("SCITEX_DIR", str(Path.home() / ".scitex")))
    return root.expanduser() / "notification/runtime/documents"


@dataclass(frozen=True)
class TransportProfile:
    """One sending identity for a transport. Provider secrets never shown."""

    name: str = "default"
    transport: str = "pdf"
    backend: str = "dry-run"
    sender_name: str = ""
    sender_number: str = ""
    sender_email: str = ""
    rate_max: int = 20
    rate_window_s: float = 3600.0
    smtp_profile: str = ""
    subject: str = "{transport} {job_id}"
    body: str = ""
    to: str = ""
    gateway_domain: str = ""
    number_format: str = "e164-digits"
    drop_dir: str = ""
    provider_name: str = ""
    provider: dict = field(default_factory=dict, repr=False)

    def describe(self) -> dict:
        """JSON-safe summary; provider settings named, their values hidden."""
        return {
            "profile": self.name,
            "transport": self.transport,
            "backend": self.backend,
            "sender_name": self.sender_name,
            "sender_number": self.sender_number,
            "rate_max": self.rate_max,
            "rate_window_s": self.rate_window_s,
            "smtp_profile": self.smtp_profile or None,
            "gateway_domain": self.gateway_domain or None,
            "number_format": self.number_format,
            "drop_dir": self.drop_dir or None,
            "provider": self.provider_name or None,
            "provider_settings": sorted(self.provider),
        }


def _env_key(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name or ""):
        raise DocumentError("profile name must be 1-64 characters of [A-Za-z0-9_-]")
    return ENV_PREFIX + name.upper().replace("-", "_") + "_"


def _resolve_secrets(settings: dict, from_file: set, problems: list) -> dict:
    out = {}
    for key, value in settings.items():
        value = str(value)
        if key.endswith("_file") or key.endswith("_gpg"):
            base = key[:-5] if key.endswith("_file") else key[:-4]
            try:
                out[base] = (
                    _read_password_file(value, key)
                    if key.endswith("_file")
                    else _decrypt_password_gpg(value, None, key)
                )
            except ProfileError as exc:
                problems.append(str(exc))
        elif _SECRET.search(key) and key in from_file and key not in ("key_id",):
            problems.append(
                f"provider setting {key!r} is a secret and must not be in a config "
                f"file: use {key}_file, {key}_gpg or the environment"
            )
        else:
            out[key] = value
    return out


def get_transport_profile(
    name: Optional[str] = None,
    *,
    transport: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
    config: Optional[Mapping] = None,
) -> TransportProfile:
    """Resolve a profile by ``name``, or the default one for ``transport``.

    ``config`` is the ``notification.documents`` section (read from the
    config files when omitted). Raises :class:`DocumentError` listing every
    problem, before any network traffic.
    """
    env = os.environ if environ is None else environ
    section = dict(read_config_section("documents") if config is None else config)
    if transport is not None and transport not in TRANSPORTS:
        raise DocumentError(f"transport must be one of {', '.join(TRANSPORTS)}")
    if name is None and transport is not None:
        name = (section.get("default_profiles") or {}).get(transport)
    if name is None:
        name = env.get(ENV_PREFIX + "PROFILE") or section.get("profile") or "default"
        if transport is not None:
            filed = (section.get("profiles") or {}).get(name) or {}
            if filed.get("transport", "pdf") != transport:
                name = f"{transport}-dry-run"
    prefix = _env_key(name)
    filed = dict((section.get("profiles") or {}).get(name) or {})
    env_values = {
        k[len(prefix) :].lower(): v
        for k, v in env.items()
        if k.startswith(prefix) and v
    }
    builtin = name in ("default", "pdf-dry-run", "fax-dry-run")
    if not filed and not env_values and not builtin:
        raise DocumentError(f"document profile {name!r} is not configured")
    values = {**{k: v for k, v in filed.items() if k != "provider_settings"}}
    values.update(
        {k: v for k, v in env_values.items() if not k.startswith("provider_")}
    )
    if name == "fax-dry-run":
        values.setdefault("transport", "fax")
    provider_file = {
        str(k): v for k, v in (filed.get("provider_settings") or {}).items()
    }
    provider_env = {
        k[len("provider_") :]: v
        for k, v in env_values.items()
        if k.startswith("provider_")
    }
    problems: list[str] = []
    provider = _resolve_secrets(
        {**provider_file, **provider_env},
        set(provider_file) - set(provider_env),
        problems,
    )

    def get(key: str, default: str = "") -> str:
        value = values.get(key)
        return str(value).strip() if value not in (None, "") else default

    kind = get("transport", "pdf")
    if kind not in TRANSPORTS:
        problems.append(f"transport must be one of {', '.join(TRANSPORTS)}")
        kind = "pdf"
    if transport is not None and kind != transport:
        problems.append(f"profile {name!r} is a {kind} profile, not {transport}")
    backend = get("backend", "dry-run")
    if backend not in BACKENDS_BY_TRANSPORT[kind]:
        problems.append(
            f"backend for {kind} must be one of {', '.join(BACKENDS_BY_TRANSPORT[kind])}"
        )
    sender_number = get("sender_number")
    if sender_number:
        try:
            parse_fax_number(sender_number)
        except FaxNumberError as exc:
            problems.append(f"sender_number: {exc}")
    try:
        rate_max = int(get("rate_max", "20"))
        rate_window = float(get("rate_window_s", "3600"))
        if rate_max < 1 or rate_window <= 0:
            raise ValueError
    except ValueError:
        problems.append("rate_max / rate_window_s must be positive numbers")
        rate_max, rate_window = 1, 1.0
    number_format = get("number_format", "e164-digits")
    if number_format not in NUMBER_FORMATS:
        problems.append(f"number_format must be one of {', '.join(NUMBER_FORMATS)}")
    domain = get("gateway_domain").lower()
    if backend == "email-gateway" and not _DOMAIN.match(domain):
        problems.append("gateway_domain must be a domain name")
    if backend in ("email", "email-gateway") and not get("smtp_profile"):
        problems.append("smtp_profile must name an email profile")
    if backend == "drop" and not get("drop_dir"):
        problems.append("drop_dir must name a folder")
    if backend == "http" and not get("provider"):
        problems.append("provider must name an HTTP adapter")
    subject = get("subject", "{transport} {job_id}")
    if "\r" in subject or "\n" in subject:
        problems.append("subject must be a single line")
    if problems:
        raise DocumentError(
            f"document profile {name!r} is not usable:\n  - " + "\n  - ".join(problems)
        )
    return TransportProfile(
        name=name,
        transport=kind,
        backend=backend,
        sender_name=get("sender_name"),
        sender_number=sender_number,
        sender_email=get("sender_email"),
        rate_max=rate_max,
        rate_window_s=rate_window,
        smtp_profile=get("smtp_profile"),
        subject=subject,
        body=get("body"),
        to=get("to"),
        gateway_domain=domain,
        number_format=number_format,
        drop_dir=get("drop_dir"),
        provider_name=get("provider").lower(),
        provider=provider,
    )


# EOF
