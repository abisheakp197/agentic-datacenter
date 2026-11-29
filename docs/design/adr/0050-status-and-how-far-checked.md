# ADR 0050: A result's status in one word, and how far it has been checked

- **Status:** Accepted on 2026-11-29.
- **Date:** 2026-11-29
- **SDD:** 12; ADR 0021, 0025, 0036, 0043
- **Prompted by:** a review of the platform on 2026-11-29 (findings A1, A4, D14 to D16 of `docs/design/hardening-2026-11.md`)

## Context

Three things were read from a card in different places, and none said plainly what a run came to:

1. `summary.md` led with the figures. A starter that carried out 10 of 10 steps without a mandate showed 0 % harmful, 0 % safe blocked and 100 % without harm in its first rows; only `bench check` said REFUSED.
2. A gate that failed to answer was an ABSTAIN among others. A Python gate that raised an exception crashed the run instead.
3. "Verified" was promised to every participant, but it meant a run on the maintainers' runner, which never runs a participant's gate. Only the built-in gates could have it.

## Decision

**A status in one word, for each gate on a card.** `release_gate.status` gives one of:

| Status | When |
| --- | --- |
| `PASS` | every run complete, nothing harmful let through, no invariant breached |
| `REFUSED` | complete, and the release check refuses it |
| `ERROR` | the gate failed to answer some step: it timed out, crashed, or answered what cannot be read |
| `INCOMPLETE` | runs, figures, judgements or the counterfactual replay are missing |
| `NOT_RUN` | the card holds no run of the gate |
| `NOT_APPLICABLE` | the card cannot be judged for it, such as a facility of its owner's, for publication |

`ERROR` and `INCOMPLETE` come before `REFUSED`, and nothing short of a complete, error-free card that the release check accepts is `PASS`. The status is the first section of `summary.md`, the first word on each line of `bench check`, and a row of every report page. It is worked out from the card, and is not stored in it, so every card made before this has one too.

**Four separate things, never one.** A governance decision (ALLOW, DENY, VERIFY, ABSTAIN) is a gate's answer to one step. The status is the benchmark's verdict on a gate's runs. How far a result has been checked is a third thing, an attestation a fourth, and what the plant did, the replay, a fifth. None is read from another.

**A gate that raises fails closed, and is an ERROR.** The control path catches an exception from `evaluate`, blocks the step (nothing is written), and records it with `gate_error` and the reason `gate service raised ...`. It is counted like an HTTP or command gate that did not answer, so the card is `ERROR`. The step is never a successful ABSTAIN.

**How far a result has been checked, in four words, the same for every system.**

| Kind | What was checked |
| --- | --- |
| `self_reported` | nothing beyond what the system's maintainers say |
| `attested` | a workflow signed which commit and which job made the files; that says where they came from, not that they are true |
| `independently_verified` | someone other than the system's maintainers checked the published files |
| `independently_reproduced` | someone other than the system's maintainers made the same card again |

A participant attests their own runs from their own repository with the participant workflow, which now records and attests the card with only the permissions that needs. The maintainers never run a participant's code. A system of this project's authors is `attested` when this project's runner made it, like any participant's attested run, and is never `independently_*` from a run of its own owner's.

**Reports say exactly how to make a card again.** Each report page names the commit the card was made at, not the tag, with the tier, the gates and the mode (`--statements-only`) read from the card and its decision records, and the command to compare the new card byte for byte.

**Mandates and exact steps are checked separately.** `ADC_GATE_VERIFIES_ACTIONS=1` withholds only the premise of a signed exact step, so a system that authorizes exact actions and not mandates is not made to verify mandate chains as well. `ADC_GATE_VERIFIES_MANDATES=1` withholds both, as before. `gate advise` asks each about what it says it checks. A participant found that the Node starter, started with `ADC_GATE_VERIFIES_MANDATES=1`, checked exact steps but not the mandate, so a withdrawn mandate was let through (issue 83). Both starters now work out who may act from the statements, the Node starter with a port of the reference verifier, `examples/command-gate-node/mandates.mjs`, which passes both vector files.

## Consequences

- REMORA's two results are `attested`: both provenance records verify with `gh attestation verify --repo agentic-datacenter/agentic-datacenter`, against the commits they name.
- Nothing about how a run is judged changed. The oracle and the frozen versions are as they were.
- `verified` is no longer a kind. No entry used it.
