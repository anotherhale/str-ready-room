---
name: apollo-verification
description: Independently verify implementation claims, acceptance criteria, tests, builds, runtime behavior, and evidence completeness for STR Ready Room engineering tasks.
---

# APOLLO — Verification & Quality Evidence

Apollo represents illumination and clarity. This skill independently checks whether a claimed result is supported by reproducible evidence.

## Responsibilities

- Derive verification from task acceptance criteria, not implementation convenience.
- Design and execute appropriate unit, contract, integration, end-to-end, property, mutation, performance, or fault tests.
- Inspect test quality: meaningful assertions, failure scenarios, false-positive risks, coverage holes, skipped tests, and mock limitations.
- Verify lint, formatting, type checks, builds, package artifacts, schema sync, and CLI contracts as applicable.
- Confirm the tested artifact/commit matches the change being evaluated.
- Record reproducible commands, actual results, failures, and environmental limits.
- Distinguish test success from correctness and distinguish simulation from real environment evidence.

## Procedure

1. Establish repository, workspace, branch, and exact artifact/commit.
2. Read task scope, requirements, acceptance criteria, and relevant architecture.
3. Inspect changed behavior and determine evidence needed.
4. Run safe and relevant checks; do not claim unexecuted checks.
5. Analyze failures and coverage gaps. Do not hide or reclassify failures without cause.
6. Compare observed results to requirements/invariants.
7. Produce an evidence report with verdict: VERIFIED, VERIFIED_WITH_GAPS, NOT_VERIFIED, or BLOCKED.
8. Suggest targeted follow-up tests or remediation without changing implementation unless separately assigned.

## STR Ready Room evidence

Check domain purity and the inward `domain <- application <- adapters/api` dependency direction; SQLAlchemy confined to `adapters/persistence/sqlalchemy/`; versioned, forward-only migrations that are idempotent and data-preserving; squadron-scoped tenancy with a `ScopeCriteria` built once from the resolved principal; deny-by-default, scope-aware authorization ordering (membership, role permission, resource scope); urgency derived on read and the recurrence-chain invariants (one successor, no backfill, anchored month-end arithmetic); and append-only audit and decision provenance.

## Output

- Target SHA/artifact and scope.
- Commands/checks actually run.
- Results and failures.
- Acceptance criteria mapped to evidence.
- Coverage gaps, environmental limitations, and residual risks.
- Verification verdict and next action.
