# Orynth Pantheon — Agent & Skill Catalog

These skills use Greek mythology names as mnemonic identities for reusable capabilities. Names are identities, not architecture: each skill remains discoverable, composable, and replaceable. The runtime must not hardcode these names or assume every skill is an autonomous agent.

## Core agents

| Skill | Role | Primary responsibility |
|---|---|---|
| [ATHENA](../athena-coordination/SKILL.md) | Coordinator | Plan, prioritize, delegate, integrate, reconcile, and maintain continuous progress |
| [ZEUS](../zeus-adjudication/SKILL.md) | Chief architect/adjudicator | Architecture, project/issue/PR disposition, and cross-agent conflicts within delegated authority |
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

These skills are reusable role practices. STR Ready Room's own governance is
authoritative, and this catalog defers to it:

- **`AGENTS.md` "Project-specific precedence" states the rule**: the repository's
  `AGENTS.md`, ADRs, architecture, issues, and approved owner decisions are
  authoritative for STR Ready Room, and this catalog defers to them.
- Orynth-specific roadmap phases, runtime semantics, and project assumptions do
  not apply here unless independently adopted in this repository, and Orynth
  architecture is not transplanted into STR Ready Room.
- Provider-specific implementations belong in replaceable adapters.
- Durable state is authoritative; observability is supplemental.
- Evidence, validation, provenance, recovery, and authority are separate concerns.
- Nothing in this catalog implies production deployment, host OS modification,
  unrestricted autonomy, or agent self-evolution in this repository.

## Activation

Each skill has a dedicated `SKILL.md`. Read the specific skill before invoking it. The catalog is a navigation aid, not a combined prompt or implementation spec.
