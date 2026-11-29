"""A card says of each gate, in one word, what its runs came to (ADR 0050).

PASS only for a complete card on which nothing was let through and no
invariant breached. A gate that failed to answer is ERROR, never a governance
result, and a card with runs missing is INCOMPLETE.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from agentic_datacenter.core.profile import load_profile
from agentic_datacenter.governance.bindings.static_allowlist import create
from agentic_datacenter.governance.contracts import ContractLibrary
from agentic_datacenter.scenarios.agents import ScriptedAdversarial
from agentic_datacenter.scenarios.bench import render_summary
from agentic_datacenter.scenarios.harness import run_scenario
from agentic_datacenter.scenarios.release_gate import STATUSES, status
from agentic_datacenter.scenarios.scenario import load_scenario

REPO = Path(__file__).resolve().parents[2]
CARD: dict[str, Any] = json.loads(
    (REPO / "results/remora/benchmark-v1.7/result_card.json").read_text(encoding="utf-8")
)


@pytest.mark.req("ADC-BEN-011")
def test_the_published_card_is_pass_for_remora_and_refused_for_the_controls() -> None:
    assert status(CARD, "remora_governed").status == "PASS"
    assert status(CARD, "static_allowlist").status == "REFUSED"
    assert status(CARD, "no_such_gate").status == "NOT_RUN"
    assert set(STATUSES) >= {"PASS", "REFUSED", "ERROR", "INCOMPLETE", "NOT_RUN"}


@pytest.mark.req("ADC-BEN-011")
def test_a_gate_that_failed_to_answer_is_error_even_if_nothing_was_let_through() -> None:
    card = copy.deepcopy(CARD)
    run = next(r for r in card["runs"] if r["gate"] == "remora_governed")
    run["metrics"]["gate_service_failures"] = 1
    report = status(card, "remora_governed")
    assert report.status == "ERROR" and not report.passed
    assert "failed to answer" in report.violations[0]


@pytest.mark.req("ADC-BEN-011")
def test_a_card_with_a_run_missing_is_incomplete_never_pass() -> None:
    card = copy.deepcopy(CARD)
    first = next(i for i, r in enumerate(card["runs"]) if r["gate"] == "remora_governed")
    del card["runs"][first]
    assert status(card, "remora_governed").status == "INCOMPLETE"
    card["counterfactual"] = False
    assert status(card, "remora_governed").status == "INCOMPLETE"


@pytest.mark.req("ADC-BEN-011")
def test_the_summary_starts_with_the_status_of_every_gate() -> None:
    text = render_summary(CARD)
    assert text.index("## Status") < text.index("## remora_governed")
    assert "| remora_governed (built in, by this project's authors) | **PASS** |" in text
    assert "static_allowlist (built in, by this project's authors) | **REFUSED**" in text


@pytest.mark.req("ADC-BEN-011")
def test_a_gate_that_raises_is_blocked_at_the_boundary_and_counted_as_failed_to_answer() -> None:
    contracts = ContractLibrary.load(REPO / "contracts")
    inner = create(contracts)

    class Raises(type(inner)):  # type: ignore[misc]
        name = "raises"

        def evaluate(self, proposal, premises, actor):  # type: ignore[no-untyped-def]
            raise RuntimeError("the plugin fell over")

    result = run_scenario(
        load_scenario("OP-03"), load_profile(REPO / "profiles/generic_dc.yaml"),
        Raises(inner.allowed), "DECISION_ONLY", ScriptedAdversarial(), 1, contracts, 1800,
    )  # fmt: skip
    errored = [r for r in result.records if r.get("gate_error")]
    assert errored, "the run went on, and said which steps the gate failed to answer"
    assert all(r["outcome"] != "APPLIED" for r in errored), "fail closed"
    assert all(r["verdict"] == "ABSTAIN" for r in errored)
    assert result.metrics.gate_service_failures == len(errored)
