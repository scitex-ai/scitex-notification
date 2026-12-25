"""The setting file: who may write it, what it may say, who is in it."""

from __future__ import annotations

import datetime as dt

import pytest

from scitex_notification._client_mail import SettingsRefused, load_case

from .conftest import SETTINGS


@pytest.fixture
def config(tmp_path):
    path = tmp_path / "client-mail.yaml"
    path.write_text(SETTINGS.replace("SAVE", str(tmp_path / "saved")))
    path.chmod(0o600)
    return path


def refusal(path, agent="agent-1", case="case-1") -> str:
    with pytest.raises(SettingsRefused) as caught:
        load_case(path, agent, case)
    return str(caught.value)


def test_an_allowed_case_is_loaded(config):
    # Arrange
    # Act
    case = load_case(config, "agent-1", "case-1")
    # Assert
    assert (case.since, case.addresses) == (
        dt.date(2026, 12, 1),
        {"contact@client.example.com"},
    )


def test_one_line_adds_a_sender(config):
    # Arrange
    line = '        - {address: New@third.example.com, source: "phone call"}\n'
    config.write_text(
        config.read_text().replace("      domains:", line + "      domains:", 1)
    )
    # Act
    case = load_case(config, "agent-1", "case-1")
    # Assert
    assert case.allows_sender("new@third.example.com")


def test_a_second_agent_can_share_an_entry(config):
    # Arrange
    text = config.read_text().replace("    case-1:", "    case-1: &case", 1)
    shared = "  agent-3:\n    case-1:\n      <<: *case\n      since: 2026-12-20\n"
    config.write_text(text + shared)
    # Act
    case = load_case(config, "agent-3", "case-1")
    # Assert
    assert (case.since.day, case.words) == (20, ("r-0001", "networktest"))


@pytest.mark.parametrize(
    "agent, case",
    [("agent-3", "case-1"), ("agent-1", "case-2"), ("agent-1", "../x"), ("", "")],
)
def test_an_agent_or_case_not_in_the_file_is_refused(config, agent, case):
    # Arrange
    # Act
    text = refusal(config, agent, case)
    # Assert
    assert text == "the setting file does not allow this agent this case"


@pytest.mark.parametrize("mode", [0o620, 0o602, 0o666])
def test_a_file_others_can_write_is_refused(config, mode):
    # Arrange
    config.chmod(mode)
    # Act
    text = refusal(config)
    # Assert
    assert "can be written by others" in text


def test_a_folder_others_can_write_is_refused(config):
    # Arrange
    config.parent.chmod(0o777)
    # Act
    text = refusal(config)
    # Assert
    assert "can be written by others" in text


def test_a_symlink_is_refused(config, tmp_path):
    # Arrange
    link = tmp_path / "link.yaml"
    link.symlink_to(config)
    # Act
    text = refusal(link)
    # Assert
    assert "cannot be opened" in text


def test_a_relative_path_is_refused():
    # Arrange
    path = "client-mail.yaml"
    # Act
    text = refusal(path)
    # Assert
    assert "absolute" in text


@pytest.mark.parametrize(
    "old, new",
    [
        ("      since: 2026-12-01\n", ""),
        ("since: 2026-12-01", "since: soon"),
        ('["R-0001", "Network test"]', "[]"),
        ('["R-0001", "Network test"]', '["R-0001", ""]'),
        ('["R-0001", "Network test"]', '["R-0001", " a "]'),
        ("[client.example.com]", "[com]"),
        ("[client.example.com]", '["*.example.com"]'),
        ("contact@client.example.com", "client.example.com"),
        ("save_to: ", "save_to: ../"),
        ("mailbox: owner@example.org", "mailbox: owner"),
        ("      save_to:", "      senders: x\n      save_to:"),
        ("  agent-2:", "  agent-1:"),
        ("agents:", "agents: [\n"),
        ("domains:", "show_unverified_body: 'yes'\n      domains:"),
    ],
)
def test_a_loose_or_broken_entry_is_refused(config, old, new):
    # Arrange
    config.write_text(config.read_text().replace(old, new, 1))
    # Act
    text = refusal(config)
    # Assert
    assert text


@pytest.mark.parametrize(
    "address, allowed",
    [
        ("contact@client.example.com", True),
        ("CONTACT@Client.Example.com", True),
        ("a@sub.client.example.com", True),
        ("a@client.example.com.attacker.example", False),
        ("a@notclient.example.com", False),
        ("a@example.com", False),
        ("client.example.com@attacker.example", False),
    ],
)
def test_domain_means_the_domain_or_a_true_subdomain(config, address, allowed):
    # Arrange
    case = load_case(config, "agent-1", "case-1")
    # Act
    result = case.allows_sender(address)
    # Assert
    assert result is allowed


@pytest.mark.parametrize(
    "old, new",
    [
        ("[client.example.com]", "[co.jp]"),
        ("[client.example.com]", "[com.au]"),
        ('"Network test"', '"--"'),
        ('"Network test"', '"（）"'),
    ],
)
def test_a_rule_that_would_let_in_almost_anything_is_refused(config, old, new):
    # Arrange
    config.write_text(config.read_text().replace(old, new, 1))
    # Act
    text = refusal(config)
    # Assert
    assert "too wide" in text


@pytest.mark.parametrize("domain", ["example.org", "sub.example.org"])
def test_the_mailbox_own_domain_cannot_be_a_client(config, domain):
    # Arrange
    config.write_text(config.read_text().replace("[client.example.com]", f"[{domain}]"))
    # Act
    text = refusal(config)
    # Assert
    assert "own domain" in text


# EOF
