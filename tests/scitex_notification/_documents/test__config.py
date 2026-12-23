"""Transport profiles from the config section and the environment."""

import os

import pytest

from scitex_notification._documents import DocumentError, get_transport_profile

FAX = {
    "default_profiles": {"fax": "office-fax"},
    "profiles": {
        "office-fax": {
            "transport": "fax",
            "backend": "http",
            "provider": "sinch",
            "sender_number": "03-1234-5678",
            "provider_settings": {"project_id": "p1", "key_id": "k1"},
        }
    },
}


def test_unconfigured_default_is_a_pdf_dry_run():
    # Arrange
    config = {}
    # Act
    profile = get_transport_profile(environ={}, config=config)
    # Assert
    assert (profile.transport, profile.backend) == ("pdf", "dry-run")


def test_transport_fax_without_configuration_is_a_fax_dry_run():
    # Arrange
    config = {}
    # Act
    profile = get_transport_profile(transport="fax", environ={}, config=config)
    # Assert
    assert (profile.name, profile.transport, profile.backend) == (
        "fax-dry-run", "fax", "dry-run")  # fmt: skip


def test_transport_fax_picks_the_configured_default_and_env_secret():
    # Arrange
    env = {"SCITEX_NOTIFICATION_DOCUMENT_OFFICE_FAX_PROVIDER_KEY_SECRET": "s3"}
    # Act
    profile = get_transport_profile(transport="fax", environ=env, config=FAX)
    # Assert
    assert (profile.name, profile.backend, profile.provider) == (
        "office-fax", "http", {"project_id": "p1", "key_id": "k1", "key_secret": "s3"})  # fmt: skip


def test_secret_in_a_config_file_is_refused():
    # Arrange
    config = {"profiles": {"f": {"transport": "fax", "backend": "http",
              "provider": "sinch", "provider_settings": {"key_secret": "x"}}}}  # fmt: skip
    # Act
    ctx = pytest.raises(DocumentError, match="must not be in a config file")
    # Assert
    with ctx:
        get_transport_profile("f", environ={}, config=config)


def test_secret_file_must_be_private(tmp_path):
    # Arrange
    secret = tmp_path / "key"
    secret.write_text("s3\n")
    os.chmod(secret, 0o644)
    config = {"profiles": {"f": {"transport": "fax", "backend": "http",
              "provider": "sinch", "provider_settings": {
                  "key_secret_file": str(secret)}}}}  # fmt: skip
    # Act
    ctx = pytest.raises(DocumentError, match="chmod 600")
    # Assert
    with ctx:
        get_transport_profile("f", environ={}, config=config)


def test_secret_file_is_read_when_private(tmp_path):
    # Arrange
    secret = tmp_path / "key"
    secret.write_text("s3\n")
    os.chmod(secret, 0o600)
    config = {"profiles": {"f": {"transport": "fax", "backend": "http",
              "provider": "sinch", "provider_settings": {
                  "key_secret_file": str(secret)}}}}  # fmt: skip
    # Act
    profile = get_transport_profile("f", environ={}, config=config)
    # Assert
    assert profile.provider["key_secret"] == "s3"


def test_describe_never_shows_secret_values():
    # Arrange
    env = {"SCITEX_NOTIFICATION_DOCUMENT_OFFICE_FAX_PROVIDER_KEY_SECRET": "s3cr3t"}
    profile = get_transport_profile("office-fax", environ=env, config=FAX)
    # Act
    shown = repr(profile) + repr(profile.describe())
    # Assert
    assert "s3cr3t" not in shown


def test_every_problem_is_listed():
    # Arrange
    config = {"profiles": {"g": {"transport": "fax", "backend": "email-gateway",
              "number_format": "weird", "rate_max": "0"}}}  # fmt: skip
    try:
        get_transport_profile("g", environ={}, config=config)
        message = ""
    except DocumentError as exc:
        message = str(exc)
    # Act
    named = [s for s in ("gateway_domain", "smtp_profile", "number_format",
                         "rate_max") if s in message]  # fmt: skip
    # Assert
    assert len(named) == 4


def test_unknown_profile_is_refused():
    # Arrange
    config = {}
    # Act
    ctx = pytest.raises(DocumentError, match="not configured")
    # Assert
    with ctx:
        get_transport_profile("nope", environ={}, config=config)


def test_pdf_profile_cannot_be_used_as_fax():
    # Arrange
    config = {"profiles": {"office": {"transport": "pdf", "backend": "dry-run"}}}
    # Act
    ctx = pytest.raises(DocumentError, match="not fax")
    # Assert
    with ctx:
        get_transport_profile("office", transport="fax", environ={}, config=config)
