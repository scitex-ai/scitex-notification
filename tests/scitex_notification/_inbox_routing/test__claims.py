"""ClaimStore and decide: exactly one owner per mail."""

from __future__ import annotations

import datetime as dt
import threading

import pytest

from scitex_notification._inbox_routing import (
    ClaimRefused,
    ClaimStore,
    decide,
    mail_key,
    route_mail,
)
from tests.scitex_notification._inbox_routing.conftest import KEY, RECEIVED

SOON = RECEIVED + dt.timedelta(minutes=5)
LATE = RECEIVED + dt.timedelta(minutes=31)


def _decide(config, store, agent, body="ACME の入札", now=SOON, apply=True):
    route = route_mail("相談", body, config)
    return decide(
        KEY, route, agent, config, store, received=RECEIVED, now=now, apply=apply
    )


def test_two_agents_and_one_mail_exactly_one_answers(config, store):
    # Arrange: the dry demonstration; both agents see the same unthreaded mail
    agents = ["paper-scitex-clew", "office"]
    # Act
    actions = {agent: _decide(config, store, agent).action for agent in agents}
    # Assert
    assert actions == {"paper-scitex-clew": "skip", "office": "answer"}


def test_the_other_agent_sees_who_claimed_it(config, store):
    # Arrange
    _decide(config, store, "office")
    # Act
    decision = _decide(config, store, "paper-scitex-clew")
    # Assert
    assert (decision.owner, decision.reason) == ("office", "claimed by office")


def test_before_the_claim_the_other_agent_skips_and_names_the_routed_agent(
    config, store
):
    # Arrange
    # Act
    decision = _decide(config, store, "paper-scitex-clew")
    # Assert
    assert decision.reason == "routed to office (keyword)"


def test_a_skip_writes_no_claim(config, store):
    # Arrange
    # Act
    _decide(config, store, "paper-scitex-clew")
    # Assert
    assert store.get(KEY) is None


def test_asking_twice_is_still_one_owner_and_still_answer(config, store):
    # Arrange
    _decide(config, store, "office")
    # Act
    decision = _decide(config, store, "office")
    # Assert
    assert decision.action == "answer"


def test_a_dry_run_writes_nothing(config, store):
    # Arrange
    # Act
    _decide(config, store, "office", apply=False)
    # Assert
    assert store.get(KEY) is None


def test_a_dry_run_says_what_would_happen(config, store):
    # Arrange
    # Act
    decision = _decide(config, store, "office", apply=False)
    # Assert
    assert (decision.action, decision.reason) == ("answer", "would claim (keyword)")


def test_twenty_simultaneous_claims_have_one_winner(tmp_path):
    # Arrange: the same key claimed from 20 threads released together
    store = ClaimStore(tmp_path / "claims")
    start = threading.Barrier(20)
    won = []

    def claim(index):
        start.wait()
        if store.claim(KEY, f"agent-{index}", "tag")[0]:
            won.append(index)

    threads = [threading.Thread(target=claim, args=(i,)) for i in range(20)]
    # Act
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    # Assert
    assert len(won) == 1


def test_every_loser_reads_the_winners_record(tmp_path):
    # Arrange
    store = ClaimStore(tmp_path / "claims")
    store.claim(KEY, "office", "tag")
    # Act
    won, claim = store.claim(KEY, "affairs", "tag")
    # Assert
    assert (won, claim.owner) == (False, "office")


def test_an_unplaced_mail_is_the_dispatchers_to_dispatch(config, store):
    # Arrange
    # Act
    decision = _decide(config, store, "affairs", body="元気ですか")
    # Assert
    assert decision.action == "dispatch"


def test_an_unplaced_mail_is_skipped_by_everyone_else(config, store):
    # Arrange
    # Act
    decision = _decide(config, store, "office", body="元気ですか")
    # Assert
    assert decision.action == "skip"


def test_the_dispatcher_hands_it_on_and_the_chosen_agent_answers(config, store):
    # Arrange
    _decide(config, store, "affairs", body="元気ですか")
    store.assign(KEY, "office", "affairs")
    # Act
    decision = _decide(config, store, "office", body="元気ですか")
    # Assert
    assert decision.action == "answer"


def test_after_handing_on_the_dispatcher_skips(config, store):
    # Arrange
    _decide(config, store, "affairs", body="元気ですか")
    store.assign(KEY, "office", "affairs")
    # Act
    decision = _decide(config, store, "affairs", body="元気ですか")
    # Assert
    assert (decision.action, decision.owner) == ("skip", "office")


def test_only_the_owner_can_hand_a_mail_on(config, store):
    # Arrange
    _decide(config, store, "office")
    # Act
    def call():
        return store.assign(KEY, "paper-scitex-clew", "paper-scitex-clew")
    # Assert
    with pytest.raises(ClaimRefused):
        call()


def test_an_unclaimed_mail_cannot_be_handed_on(store):
    # Arrange
    # Act
    def call():
        return store.assign(KEY, "office", "affairs")
    # Assert
    with pytest.raises(ClaimRefused):
        call()


def test_a_hand_over_is_kept_in_the_history(config, store):
    # Arrange
    _decide(config, store, "office")
    # Act
    claim = store.assign(KEY, "affairs", "office")
    # Assert
    assert [(s["from"], s["to"]) for s in claim.history] == [("office", "affairs")]


def test_the_fallback_owner_waits_before_taking_over(config, store):
    # Arrange
    # Act
    decision = _decide(config, store, "affairs", now=SOON)
    # Assert
    assert decision.action == "skip"


def test_the_fallback_owner_takes_an_unclaimed_mail_after_the_wait(config, store):
    # Arrange
    # Act
    decision = _decide(config, store, "affairs", now=LATE)
    # Assert
    assert (decision.action, decision.reason) == ("answer", "yours (fallback)")


def test_a_non_fallback_agent_never_takes_over(config, store):
    # Arrange
    # Act
    decision = _decide(config, store, "paper-scitex-clew", now=LATE)
    # Assert
    assert decision.action == "skip"


def test_the_fallback_owner_does_not_take_a_claimed_mail(config, store):
    # Arrange
    _decide(config, store, "office")
    # Act
    decision = _decide(config, store, "affairs", now=LATE)
    # Assert
    assert (decision.action, decision.owner) == ("skip", "office")


def test_a_claim_file_is_owner_only(config, store):
    # Arrange
    # Act
    _decide(config, store, "office")
    # Assert
    assert {p.stat().st_mode & 0o777 for p in store.directory.glob("*.json")} == {0o600}


def test_a_claim_file_does_not_hold_the_message_id(config, store):
    # Arrange
    # Act
    _decide(config, store, "office")
    # Assert
    assert "mail-1@example.org" not in next(store.directory.glob("*.json")).read_text()


def test_no_temporary_file_is_left_behind(config, store):
    # Arrange
    # Act
    _decide(config, store, "office")
    _decide(config, store, "office")
    # Assert
    assert list(store.directory.glob(".*")) == []


def test_mail_key_prefers_the_message_id():
    # Arrange
    # Act
    key = mail_key("<a@b>", "agent@example.org", 7)
    # Assert
    assert key == "message-id:<a@b>"


def test_mail_key_falls_back_to_mailbox_and_uid():
    # Arrange
    # Act
    key = mail_key(None, "Agent@Example.org", 7)
    # Assert
    assert key == "uid:agent@example.org/INBOX/7"


def test_mail_key_needs_an_identifier():
    # Arrange
    # Act
    def call():
        return mail_key(None, "agent@example.org", None)
    # Assert
    with pytest.raises(ClaimRefused):
        call()
