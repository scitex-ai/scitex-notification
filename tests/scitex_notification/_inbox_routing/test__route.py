"""route_mail: one agent per mail, from the mail and the knob alone."""

from __future__ import annotations

from dataclasses import replace

import pytest

from scitex_notification._inbox_routing import named_agent, route_mail


@pytest.mark.parametrize(
    "subject",
    [
        "[office] 見積の件",
        "@office 見積の件",
        "office: 見積の件",
        "OFFICE：見積の件",
        "Re: [office] x",
    ],
)
def test_a_tag_at_the_start_of_the_subject_names_the_agent(config, subject):
    # Arrange
    # Act
    route = route_mail(subject, "", config)
    # Assert
    assert (route.agent, route.how) == ("office", "tag")


@pytest.mark.parametrize(
    "subject, agent",
    [
        ("Re: [SciTeX-office] DONE: x", "office"),
        ("Re: [SciTeX][office] DONE: x", "office"),
        ("[SciTeX-paper-scitex-clew] FYI: y", "paper-scitex-clew"),
    ],
)
def test_a_notice_subject_tag_names_its_agent(config, subject, agent):
    # Arrange
    # Act
    route = route_mail(subject, "", config)
    # Assert
    assert (route.agent, route.how) == (agent, "tag")


def test_a_tag_on_the_first_body_line_names_the_agent(config):
    # Arrange
    # Act
    route = route_mail("お願い", "\n\n@paper-scitex-clew\n図を直して", config)
    # Assert
    assert (route.agent, route.how) == ("paper-scitex-clew", "tag")


def test_a_tag_wins_over_keywords(config):
    # Arrange
    # Act
    route = route_mail("[affairs] ACME の入札", "", config)
    # Assert
    assert route.agent == "affairs"


def test_an_unknown_tag_is_not_a_tag(config):
    # Arrange
    # Act
    agent = named_agent("[urgent] ACME", config)
    # Assert
    assert agent is None


def test_a_name_in_the_middle_of_a_line_is_not_a_tag(config):
    # Arrange
    # Act
    agent = named_agent("please ask office: about it", config)
    # Assert
    assert agent is None


def test_keywords_name_the_agent(config):
    # Arrange
    # Act
    route = route_mail("相談", "ACME の入札説明書を読んでください", config)
    # Assert
    assert (route.agent, route.how) == ("office", "keyword")


def test_keywords_ignore_case(config):
    # Arrange
    # Act
    route = route_mail("CLEW の Manuscript", "", config)
    # Assert
    assert route.agent == "paper-scitex-clew"


def test_more_matching_keywords_win(config):
    # Arrange
    # Act
    route = route_mail("", "invoice と ACME の入札", config)
    # Assert
    assert route.agent == "office"


def test_a_tie_goes_to_the_dispatcher_marked_ambiguous(config):
    # Arrange
    # Act
    route = route_mail("", "clew と ACME", config)
    # Assert
    assert (route.agent, route.how) == ("affairs", "ambiguous")


def test_a_tie_reports_the_candidates(config):
    # Arrange
    # Act
    route = route_mail("", "clew と ACME", config)
    # Assert
    assert set(route.candidates) == {"office", "paper-scitex-clew"}


def test_no_match_goes_to_the_dispatcher(config):
    # Arrange
    # Act
    route = route_mail("こんにちは", "元気ですか", config)
    # Assert
    assert (route.agent, route.how) == ("affairs", "no-match")


def test_the_same_mail_gets_the_same_agent_every_time(config):
    # Arrange
    # Act
    routes = {route_mail("相談", "官公需の件", config).agent for _ in range(20)}
    # Assert
    assert routes == {"office"}


@pytest.mark.parametrize(
    "line",
    ["Office さん、これを見て", "officeさんへ", "bot-office 様", "[bot-office] x", "@BOT-office x"],
)
def test_a_line_that_addresses_an_agent_names_it(config, line):
    # Arrange
    # Act
    route = route_mail("お願い", line, config)
    # Assert
    assert (route.agent, route.how) == ("office", "tag")


@pytest.mark.parametrize(
    "line", ["田中さん、これを見て", "other さん、これ", "今日 office さんに聞いた"]
)
def test_a_line_about_somebody_else_names_nobody(config, line):
    # Arrange
    # Act
    route = route_mail("お願い", line, config)
    # Assert
    assert route.how == "no-match"


@pytest.mark.parametrize(
    "subject, agent",
    [("入札 官公需 clew", "paper-scitex-clew"), ("入札 官公需", "office")],
)
def test_a_general_agent_counts_only_when_no_other_matches(config, subject, agent):
    # Arrange
    general = replace(config, general_agents=("office",))
    # Act
    route = route_mail(subject, "", general)
    # Assert
    assert (route.agent, route.how) == (agent, "keyword")
