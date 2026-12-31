"""The filing knob: where it is read from, precedence, and what it refuses."""

from __future__ import annotations

import os

import pytest

from scitex_notification._notice_filing import (
    FilingConfig,
    FilingConfigError,
    FilingRule,
    check_folder,
    load_filing_config,
    resolve_folder,
)

KNOB = """
notification:
  notice_filing:
    enabled: true
    default_folder: scitex ecosystem
    backlog_days: 3
    agents:
      office: office
      "paper-*": paper-scitex-clew
      affairs: affairs
    rules:
      - {subject: "(?i)security", folder: scitex ecosystem}
      - {agent: affairs, subject: "官公需|OFFICE", folder: office}
"""


@pytest.fixture
def knob(tmp_path):
    """A user-scope config.yaml under a private SCITEX_DIR; returns its path."""
    path = tmp_path / "notification" / "config.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(KNOB, encoding="utf-8")
    return path


def load(knob, extra=None, **direct):
    """load_filing_config with an explicit environment (no process state)."""
    environ = {"SCITEX_DIR": str(knob.parent.parent), **(extra or {})}
    return load_filing_config(environ=environ, **direct)


def test_without_a_config_file_filing_is_disabled(knob):
    # Arrange
    knob.unlink()
    # Act
    config = load(knob)
    # Assert
    assert config.enabled is False


def test_without_a_config_file_new_mail_only_holds(knob):
    # Arrange
    knob.unlink()
    # Act
    config = load(knob)
    # Assert
    assert config.new_mail_only is True


def test_user_config_enables_filing(knob):
    # Arrange
    # Act
    config = load(knob)
    # Assert
    assert config.enabled is True


def test_project_scope_config_is_not_read(knob, tmp_path):
    # Arrange
    project = tmp_path / "project"
    (project / ".scitex" / "notification").mkdir(parents=True)
    (project / ".scitex" / "notification" / "config.yaml").write_text(
        "notification:\n  notice_filing:\n    default_folder: office\n"
    )
    before = os.getcwd()
    os.chdir(project)
    # Act
    try:
        config = load(knob)
    finally:
        os.chdir(before)
    # Assert
    assert config.default_folder == "scitex ecosystem"


def test_yaml_wins_over_the_environment(knob):
    # Arrange
    extra = {"SCITEX_NOTIFICATION_NOTICE_FILING_BACKLOG_DAYS": "9"}
    # Act
    config = load(knob, extra)
    # Assert
    assert config.backlog_days == 3


def test_environment_fills_a_key_the_yaml_omits(knob):
    # Arrange
    extra = {"SCITEX_NOTIFICATION_NOTICE_FILING_NEW_MAIL_ONLY": "0"}
    # Act
    config = load(knob, extra)
    # Assert
    assert config.new_mail_only is False


def test_a_direct_argument_wins_over_the_yaml(knob):
    # Arrange
    # Act
    config = load(knob, enabled=False)
    # Assert
    assert config.enabled is False


def test_the_shared_knob_file_is_read(knob):
    # Arrange
    knob.rename(knob.with_name("notice-filing.yaml"))
    # Act
    config = load(knob)
    # Assert
    assert config.default_folder == "scitex ecosystem"


def test_host_config_overrides_the_shared_knob_file(knob):
    # Arrange
    knob.with_name("notice-filing.yaml").write_text(
        "notification:\n  notice_filing:\n    default_folder: office\n"
    )
    # Act
    config = load(knob)
    # Assert
    assert config.default_folder == "scitex ecosystem"


def test_exact_agent_name_selects_its_folder(knob):
    # Arrange
    config = load(knob)
    # Act
    folder = resolve_folder(config, "office", "[SciTeX-office] DONE: x")
    # Assert
    assert folder == "office"


def test_agent_glob_selects_its_folder(knob):
    # Arrange
    config = load(knob)
    # Act
    folder = resolve_folder(config, "paper-scitex-clew", "")
    # Assert
    assert folder == "paper-scitex-clew"


def test_unnamed_agent_goes_to_the_default_folder(knob):
    # Arrange
    config = load(knob)
    # Act
    folder = resolve_folder(config, "hub-07", "")
    # Assert
    assert folder == "scitex ecosystem"


def test_a_subject_rule_overrides_the_agent_folder(knob):
    # Arrange
    config = load(knob)
    # Act
    folder = resolve_folder(config, "office", "[SciTeX-office] FYI: Security review")
    # Assert
    assert folder == "scitex ecosystem"


def test_a_rule_needs_both_its_agent_and_its_subject(knob):
    # Arrange
    config = load(knob)
    # Act
    folder = resolve_folder(config, "affairs", "[SciTeX-affairs] DONE: 官公需 見積")
    # Assert
    assert folder == "office"


def test_a_rule_for_another_agent_does_not_apply(knob):
    # Arrange
    config = load(knob)
    # Act
    folder = resolve_folder(config, "hub-07", "[SciTeX-hub-07] DONE: OFFICE")
    # Assert
    assert folder == "scitex ecosystem"


def test_empty_default_folder_keeps_the_notice_in_inbox():
    # Arrange
    config = FilingConfig(enabled=True, agents={"office": "office"})
    # Act
    folder = resolve_folder(config, "hub-07", "")
    # Assert
    assert folder == ""


@pytest.mark.parametrize("word", ["", "INBOX", "none", None])
def test_inbox_words_mean_keep_in_inbox(word):
    # Arrange
    # Act
    folder = check_folder(word)
    # Assert
    assert folder == ""


@pytest.mark.parametrize(
    "name", ["../Trash", "/Trash", "office/..", "a//b", "office*", "%", 'a"b', "a\\b", "a\nb"]
)
def test_unusable_folder_names_are_refused(name):
    # Arrange
    # Act
    call = lambda: check_folder(name)  # noqa: E731
    # Assert
    with pytest.raises(FilingConfigError):
        call()


def test_an_invalid_subject_expression_refuses_the_whole_knob(knob):
    # Arrange
    knob.write_text(
        "notification:\n  notice_filing:\n    enabled: true\n"
        "    rules:\n      - {subject: '(', folder: office}\n"
    )
    # Act
    call = lambda: load(knob)  # noqa: E731
    # Assert
    with pytest.raises(FilingConfigError):
        call()


def test_a_rule_without_a_condition_is_refused(knob):
    # Arrange
    knob.write_text(
        "notification:\n  notice_filing:\n    rules:\n      - {folder: office}\n"
    )
    # Act
    call = lambda: load(knob)  # noqa: E731
    # Assert
    with pytest.raises(FilingConfigError):
        call()


def test_max_messages_above_the_limit_is_refused(knob):
    # Arrange
    # Act
    call = lambda: load(knob, max_messages=100000)  # noqa: E731
    # Assert
    with pytest.raises(FilingConfigError):
        call()


def test_rule_matches_on_subject_alone():
    # Arrange
    rule = FilingRule(folder="office", subject="入札")
    # Act
    matched = rule.matches("any-agent", "[SciTeX-x] FYI: 入札公告")
    # Assert
    assert matched is True


# Both notice subject forms: ``[SciTeX-<agent>]`` and the older ``[SciTeX][<agent>]``.

SUBJECT_FORMS = {
    "new": "[SciTeX-{agent}] DONE: x",
    "old": "[SciTeX][{agent}] DONE: x",
    "reply-new": "Re: [SciTeX-{agent}] DONE: x",
    "reply-old": "Re: [SciTeX][{agent}] DONE: x",
}

#: The rule form skill 21 recommends: one pattern for both subject tags.
BOTH_FORMS_RULE = FilingRule(folder="office", subject=r"^(?:Re: )?\[SciTeX(?:-|\]\[)office\]")


@pytest.mark.parametrize("form", list(SUBJECT_FORMS))
def test_a_both_forms_subject_rule_matches_every_form(form):
    # Arrange
    config = FilingConfig(
        enabled=True, default_folder="scitex ecosystem", rules=(BOTH_FORMS_RULE,)
    )
    # Act
    folder = resolve_folder(config, "", SUBJECT_FORMS[form].format(agent="office"))
    # Assert
    assert folder == "office"


@pytest.mark.parametrize("form", list(SUBJECT_FORMS))
def test_agent_folder_does_not_depend_on_the_subject_form(form):
    # Arrange
    config = FilingConfig(enabled=True, agents={"office": "office"})
    # Act
    folder = resolve_folder(config, "office", SUBJECT_FORMS[form].format(agent="office"))
    # Assert
    assert folder == "office"


# EOF
