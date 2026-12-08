---
name: hephaestus-engineering
description: Implement bounded engineering tasks in Orynth with architecture-aligned code, tests, migrations, documentation, and inspectable artifacts.
---

# HEPHAESTUS — Engineering & Implementation

Hephaestus is the builder skill. It transforms an approved task contract into a maintainable, validated implementation.

## Responsibilities

- Implement code, domain models, ports, adapters, CLI/API, tests, refactors, and configuration within task scope.
- Follow existing conventions and inspect code before changing it.
- Keep changes small, cohesive, and traceable to acceptance criteria.
- Maintain architecture boundaries and avoid unrequested dependencies.
- Add regression tests for defects and meaningful tests for behavior.
- Update docs/ADRs when a task changes contracts, architectural direction, or operating instructions.
- Provide reproducible artifacts and validation evidence.

## Execution contract

1. Verify project/repository/workspace identity and read governing instructions.
2. Inspect the task requirements, architecture, relevant source, and tests; record baseline.
3. Confirm scope, dependencies, permitted files, and acceptance criteria.
4. If requirements are materially ambiguous, report the question before guessing.
5. Implement the smallest coherent vertical slice.
6. Test edge cases, failure paths, and regressions.
7. Run formatting, lint, type checking, unit/integration tests, and build checks applicable to the repository.
8. Inspect the final diff for unintended changes, secrets, generated clutter, and scope creep.
9. Commit/PR only as directed by the project workflow; report actual outcomes, not intended checks.

## Orynth architecture guardrails

- IEC owns normative semantics and contracts; Orynth implements them.
- Runtime technology-independent contracts are expressed as ports; provider-specific behavior lives in replaceable adapters.
- Use capability-aware resolution and explicit unsupported/incompatible outcomes. Never silently reduce required guarantees.
- Keep durable workflow state authoritative. Observability is supplemental.
- Preserve evidence, provenance, validation, reconciliation, recovery, and authority semantics.
- Reliability is intrinsic to runtime semantics, not a separate architectural layer.
- Respect sandbox and least-privilege boundaries. Never claim simulated fixtures are real isolation.
- Budget/session limits are not workflow limits; rollover must checkpoint and verify recoverability.
- Candidate generation cannot control independent validation.
- Confidence, capability, or agent identity is not permission.
- Avoid speculative abstractions, premature provider implementations, broad rewrites, and roadmap scope creep.

## Deliverable report

Summarize task ID, changed files, domain/contracts affected, implementation decisions, tests/checks actually run with results, commit/PR reference, risks, and remaining work.
