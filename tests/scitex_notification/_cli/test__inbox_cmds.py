"""`scitex-notification inbox show-config|route|claim|assign|show-claim`."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from scitex_notification._cli._main import cli

KNOB = """
notification:
  inbox_routing:
    enabled: true
    dispatcher: affairs
    agents:
      office: [入札, ACME]
      paper-scitex-clew: [clew]
"""
SUBJECT = "ACME の入札について"


@pytest.fixture
def env(tmp_path):
    folder = tmp_path / "scitex" / "notification"
    folder.mkdir(parents=True)
    (folder / "inbox-routing.yaml").write_text(KNOB, encoding="utf-8")
    return {"SCITEX_DIR": str(tmp_path / "scitex"), "SCITEX_NOTIFICATION_CONFIG": ""}


def _run(env, *args):
    result = CliRunner().invoke(cli, ["inbox", *args], env=env)
    return result.exit_code, json.loads(result.output)


def _claim(env, agent, *extra):
    return _run(
        env, "claim", "--agent", agent, "--uid", "600", "--subject", SUBJECT, *extra
    )[1]


def test_cli_two_agents_one_mail_exactly_one_answers(env):
    # Arrange: two simulated agents read the same unthreaded mail (uid 600)
    agents = ["paper-scitex-clew", "office", "paper-scitex-clew"]
    # Act
    actions = [_claim(env, agent)["action"] for agent in agents]
    # Assert
    assert actions == ["skip", "answer", "skip"]


def test_cli_the_skipping_agent_is_told_who_owns_it(env):
    # Arrange
    _claim(env, "office")
    # Act
    payload = _claim(env, "paper-scitex-clew")
    # Assert
    assert payload["owner"] == "office"


def test_cli_claim_dry_run_writes_nothing(env):
    # Arrange
    _claim(env, "office", "--dry-run")
    # Act
    payload = _run(env, "show-claim", "--uid", "600")[1]
    # Assert
    assert payload["claimed"] is False


def test_cli_show_claim_names_the_owner(env):
    # Arrange
    _claim(env, "office")
    # Act
    payload = _run(env, "show-claim", "--uid", "600")[1]
    # Assert
    assert payload["owner"] == "office"


def test_cli_route_names_the_agent_without_writing(env):
    # Arrange
    # Act
    payload = _run(env, "route", "--subject", SUBJECT)[1]
    # Assert
    assert (payload["agent"], payload["how"]) == ("office", "keyword")


def test_cli_route_reads_the_body_file(env, tmp_path):
    # Arrange
    body = tmp_path / "body.txt"
    body.write_text("@paper-scitex-clew\n図の件", encoding="utf-8")
    # Act
    payload = _run(env, "route", "--subject", "お願い", "--body-file", str(body))[1]
    # Assert
    assert payload["agent"] == "paper-scitex-clew"


def test_cli_assign_hands_the_mail_to_the_named_agent(env):
    # Arrange
    _claim(env, "office")
    # Act
    payload = _run(env, "assign", "--uid", "600", "--by", "office", "--to", "affairs")[1]
    # Assert
    assert payload["owner"] == "affairs"


def test_cli_assign_by_a_non_owner_exits_2(env):
    # Arrange
    _claim(env, "office")
    # Act
    code, _ = _run(env, "assign", "--uid", "600", "--by", "affairs", "--to", "affairs")
    # Assert
    assert code == 2


def test_cli_assign_to_an_unknown_agent_exits_2(env):
    # Arrange
    _claim(env, "office")
    # Act
    code, _ = _run(env, "assign", "--uid", "600", "--by", "office", "--to", "stranger")
    # Assert
    assert code == 2


def test_cli_claim_without_an_identifier_exits_2(env):
    # Arrange
    # Act
    code, _ = _run(env, "claim", "--agent", "office", "--subject", SUBJECT)
    # Assert
    assert code == 2


def test_cli_claim_when_disabled_exits_2(env, tmp_path):
    # Arrange
    knob = tmp_path / "scitex" / "notification" / "inbox-routing.yaml"
    knob.write_text("notification:\n  inbox_routing:\n    enabled: false\n")
    # Act
    code, _ = _run(env, "claim", "--agent", "office", "--uid", "600")
    # Assert
    assert code == 2


def test_cli_show_config_prints_the_dispatcher(env):
    # Arrange
    # Act
    payload = _run(env, "show-config")[1]
    # Assert
    assert payload["dispatcher"] == "affairs"


@pytest.fixture
def prefixed(env, tmp_path):
    knob = tmp_path / "scitex" / "notification" / "inbox-routing.yaml"
    knob.write_text(KNOB + "    name_prefixes: [bot-]\n", encoding="utf-8")
    return env


def test_cli_an_agent_with_a_prefix_claims_under_the_known_name(prefixed):
    # Arrange
    # Act
    payload = _claim(prefixed, "bot-office")
    # Assert
    assert (payload["action"], payload["owner"]) == ("answer", "office")


def test_cli_a_mail_is_handed_on_with_prefixed_names(prefixed):
    # Arrange
    _claim(prefixed, "bot-office")
    # Act
    payload = _run(
        prefixed, "assign", "--uid", "600", "--by", "bot-office", "--to", "bot-affairs"
    )[1]
    # Assert
    assert payload["owner"] == "affairs"


def test_cli_assign_to_an_unknown_name_lists_the_known_ones(env):
    # Arrange
    _claim(env, "office")
    # Act
    payload = _run(env, "assign", "--uid", "600", "--by", "office", "--to", "nobody")[1]
    # Assert
    assert payload["error"].endswith("it has: office, paper-scitex-clew, affairs")
