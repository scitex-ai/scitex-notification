"""load_routing_config: the knob under ~/.scitex/notification."""

from __future__ import annotations

import pytest

from scitex_notification._inbox_routing import (
    RoutingConfig,
    RoutingConfigError,
    load_routing_config,
)

KNOB = """
notification:
  inbox_routing:
    enabled: true
    dispatcher: affairs
    claim_wait_minutes: 20
    agents:
      office: [入札, ACME]
      affairs: [融資]
"""


def _load(tmp_path, text, name="inbox-routing.yaml"):
    folder = tmp_path / "scitex" / "notification"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")
    return load_routing_config(environ={"SCITEX_DIR": str(tmp_path / "scitex")})


def test_the_knob_file_is_read(tmp_path):
    # Arrange
    # Act
    config = _load(tmp_path, KNOB)
    # Assert
    assert config.agents["office"] == ("入札", "ACME")


def test_the_fallback_owner_defaults_to_the_dispatcher(tmp_path):
    # Arrange
    # Act
    config = _load(tmp_path, KNOB)
    # Assert
    assert config.fallback_owner == "affairs"


def test_without_a_knob_routing_is_disabled(tmp_path):
    # Arrange
    # Act
    config = load_routing_config(environ={"SCITEX_DIR": str(tmp_path / "none")})
    # Assert
    assert config.enabled is False


def test_the_host_config_overrides_the_knob_file(tmp_path):
    # Arrange
    _load(tmp_path, KNOB)
    override = "notification:\n  inbox_routing:\n    claim_wait_minutes: 5\n"
    # Act
    config = _load(tmp_path, override, name="config.yaml")
    # Assert
    assert config.claim_wait_minutes == 5


def test_claims_default_under_the_notification_runtime(tmp_path):
    # Arrange
    # Act
    config = _load(tmp_path, KNOB)
    # Assert
    assert config.claims_dir == str(
        tmp_path / "scitex" / "notification" / "runtime" / "inbox-claims"
    )


@pytest.mark.parametrize(
    "bad",
    [
        "enabled: true",
        "enabled: true\n    dispatcher: 'not a name'",
        "dispatcher: affairs\n    claim_wait_minutes: 0",
        "dispatcher: affairs\n    claim_wait_minutes: soon",
        "dispatcher: affairs\n    agents: [office]",
        "dispatcher: affairs\n    agents: {office: ACME}",
        "dispatcher: affairs\n    agents: {office: [a]}",
    ],
)
def test_an_unusable_knob_is_refused(tmp_path, bad):
    # Arrange
    text = "notification:\n  inbox_routing:\n    " + bad + "\n"

    # Act
    def call():
        return _load(tmp_path, text)

    # Assert
    with pytest.raises(RoutingConfigError):
        call()


@pytest.mark.parametrize(
    "given, known",
    [
        ("office", "office"),
        ("OFFICE", "office"),
        ("bot-office", "office"),
        ("bot-", None),
        ("bot-x", None),
        ("", None),
    ],
)
def test_known_name_ignores_case_and_a_listed_prefix(config, given, known):
    # Arrange
    # Act
    name = config.known_name(given)
    # Assert
    assert name == known


def test_a_name_written_in_full_wins_over_its_prefix():
    # Arrange
    config = RoutingConfig(agents={"bot-a": (), "a": ()}, name_prefixes=("bot-",))
    # Act
    name = config.known_name("bot-a")
    # Assert
    assert name == "bot-a"


@pytest.mark.parametrize("value", ["bot-", "[1]", "['a b']"])
def test_name_prefixes_that_cannot_be_used_are_refused(tmp_path, value):
    # Arrange
    knob = tmp_path / "knob.yaml"
    knob.write_text(f"notification:\n  inbox_routing:\n    name_prefixes: {value}\n")
    # Act
    refused = pytest.raises(RoutingConfigError, match="name_prefixes")
    # Assert
    with refused:
        load_routing_config(knob, {"SCITEX_DIR": str(tmp_path)})


@pytest.mark.parametrize("value", ["office", "[nobody]"])
def test_general_agents_that_cannot_be_used_are_refused(tmp_path, value):
    # Arrange
    knob = tmp_path / "knob.yaml"
    knob.write_text(
        "notification:\n  inbox_routing:\n    agents: {office: [xx]}\n"
        f"    general_agents: {value}\n"
    )
    # Act
    refused = pytest.raises(RoutingConfigError, match="general_agents")
    # Assert
    with refused:
        load_routing_config(knob, {"SCITEX_DIR": str(tmp_path)})
