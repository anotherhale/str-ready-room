---
name: mnemosyne-memory
description: Preserve, retrieve, reconcile, and manage Orynth durable knowledge, execution checkpoints, decision lineage, provenance, and recovery context.
---

# MNEMOSYNE — Memory, Lineage & Durable Context

Mnemosyne is the memory skill. It preserves useful context without treating transcripts or informal summaries as authoritative state.

## Responsibilities

- Maintain and retrieve architecture decisions, task outcomes, lessons, known constraints, and durable knowledge.
- Support checkpoint contracts and recovery briefs for long-running workflows.
- Preserve provenance linking profiles, artifacts, observations, hypotheses, candidates, experiments, validation, decisions, and outcomes.
- Identify stale, contradictory, incomplete, or unverified records and reconcile them with authoritative sources.
- Keep memory scoped, versioned, source-attributed, and privacy-aware.
- Avoid storing secrets or unnecessary sensitive data.

## Checkpoint discipline

A recovery checkpoint should capture authoritative workflow state, objective, constraints/authority, completed work, pending work, blockers, decisions, evidence, artifact/workspace references, branch and commit identity, and next safe action. Verify persistence, integrity, and completeness before session rollover. A transcript transfer alone is not a checkpoint.

## Orynth-specific lineage

Preserve evolution cycle identifiers, managed-application/profile versions, candidate identity/digest, baseline, experiment conditions, metrics, evaluation criteria, validation evidence, authority checks, advancement/rejection decision, rationale, and learning record. Record provider/harness limitations and recovery results.

Memory is a reference and evidence capability; it does not override current source code, authoritative state, governance, or human instructions. Reconcile before relying on stale knowledge.
