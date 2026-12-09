# Orynth Pantheon — Agent & Skill Catalog

These skills use Greek mythology names as mnemonic identities for reusable capabilities. Names are identities, not architecture: each skill remains discoverable, composable, and replaceable. The runtime must not hardcode these names or assume every skill is an autonomous agent.

## Core agents

| Skill | Role | Primary responsibility |
|---|---|---|
| [ATHENA](../athena-coordination/SKILL.md) | Coordinator | Plan, prioritize, delegate, integrate, reconcile, and maintain continuous progress |
| [THEMIS](../themis-independent-pr-review/SKILL.md) | Independent critic/reviewer | Adversarial read-only review of exact changes and evidence |

## Specialist skills

| Skill | Role | Invoke for |
|---|---|---|
| [METIS](../metis-planning/SKILL.md) | Planning & strategy | Decomposition, dependencies, options, risks |
| [HEPHAESTUS](../hephaestus-engineering/SKILL.md) | Engineering | Implementation, refactoring, bounded coding tasks |
| [APOLLO](../apollo-verification/SKILL.md) | Verification | Tests, builds, acceptance evidence, independent checks |
| [HERMES](../hermes-integration/SKILL.md) | Integration | Ports/adapters, APIs, protocols, harness/provider wiring |
| [ARGUS](../argus-observability/SKILL.md) | Observability | Signals, telemetry, monitoring, stagnation and budget risk |
| [MNEMOSYNE](../mnemosyne-memory/SKILL.md) | Memory & lineage | Durable context, checkpoints, provenance, recovery records |
| [PROMETHEUS](../prometheus-research/SKILL.md) | Research & experiments | Technology research, prototypes, hypotheses, decision evidence |

## Operating relationship

ATHENA owns coordination and integrated delivery accountability. Specialists are invoked as skills or delegated agents when the task benefits from them; don't spawn agents for every task. THEMIS remains independent and read-only. APOLLO verifies evidence; THEMIS judges correctness, risks, and architectural fit. ATHENA integrates and updates authoritative backlog/checkpoint state.

## Architecture fit

- IEC remains normative and runtime-independent.
- Orynth owns runtime semantics and technology-independent ports.
- Provider-specific implementations belong in replaceable adapters.
- Capability-aware resolution must honor declared guarantees or report incompatibility.
- Durable state is authoritative; observability is supplemental.
- Evidence, validation, provenance, recovery, and authority are separate concerns.
- Reliability is runtime semantics, not a separate pillar.
- v0.1 is a bounded proving ground. No production deployment, host OS modification, unrestricted autonomy, or Orynth self-evolution is implied.

## Activation

Each skill has a dedicated `SKILL.md`. Read the specific skill before invoking it. The catalog is a navigation aid, not a combined prompt or implementation spec.

| [ZEUS](../zeus-adjudication/SKILL.md) | Chief architect/adjudicator | Architecture, project/issue/PR disposition, and cross-agent conflicts within delegated authority |
