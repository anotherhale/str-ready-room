# Agent & Skill Architecture

## Purpose
The Pantheon provides reusable specialist capabilities and a coordination model for engineering work in STR Ready Room. Greek names are mnemonic identities, not hard-coded runtime components, permission roles, or guarantees that every capability must run as a separate autonomous process. Skills may be invoked by OpenHands or another compatible harness.

## Roles
- **ATHENA — Coordination:** reconciles repository and backlog state, plans and prioritizes work, delegates bounded tasks, prevents conflicts, integrates results, maintains checkpoints, and keeps approved work moving.
- **THEMIS — Independent review:** performs read-only, adversarial review of exact commits/PR heads; evaluates requirements, architecture, security, correctness, tests, and evidence.
- **METIS — Planning:** decomposes objectives, dependencies, options, risks, and delivery sequences.
- **HEPHAESTUS — Engineering:** implements bounded coding, refactoring, configuration, and documentation tasks.
- **APOLLO — Verification:** independently executes and evaluates tests, builds, static checks, acceptance criteria, and evidence.
- **HERMES — Integration:** handles interfaces, ports/adapters, APIs, protocols, provider and harness integration.
- **ARGUS — Observability:** evaluates telemetry, diagnostics, operational signals, progress, stagnation, and budget risk.
- **MNEMOSYNE — Memory and lineage:** maintains durable decisions, checkpoints, provenance, recovery context, and source-attributed knowledge.
- **PROMETHEUS — Research:** investigates standards, technologies, alternatives, threats, and experiments to produce decision-ready evidence.

## Responsibility boundaries
ATHENA is accountable for coordination and integrated delivery, but does not replace human authority or project governance. ATHENA must reconcile the actual repository, issues, PRs, CI, roadmap, ADRs, and checkpoints before assigning work.

THEMIS is independent of ATHENA and implementers. Reviews are bound to an exact commit SHA; any change to that SHA requires a fresh review. THEMIS never implements, remediates, commits, pushes, or merges.

APOLLO reports verification evidence and gaps. THEMIS judges correctness, risks, and architectural fit. A green test suite is necessary where required, but is not by itself an approval.

Specialist skills are composable capabilities, not necessarily autonomous agents or deployable services. Select them based on task needs; avoid unnecessary agent spawning and overlapping ownership.

## STR Ready Room alignment
- Follow the repository's `AGENTS.md`, ADRs, domain/application/adapter boundaries, security model, and current backlog as authoritative project instructions.
- Domain logic remains independent of infrastructure and transport concerns. Application services coordinate domain behavior through ports. Adapters implement external technologies.
- ASK GOOSE conversational and decision intelligence remain separate capabilities. Model output is untrusted and advisory; application authorization, acceptance, and execution remain authoritative.
- Tenant/squadron scoping is enforced at trusted application and data-access boundaries, not by trusting request-supplied scope.
- Durable state and persisted records are authoritative; telemetry and agent summaries are observations, not substitutes.
- Evidence supports claims; verification evaluates evidence; independent review evaluates the change.
- Skills do not grant merge, deployment, production, destructive-action, privilege-change, or policy-change authority.
- The project-specific roadmap and backlog in STR Ready Room supersede any Orynth-specific roadmap references retained in the imported skill source.

## Operating loop
1. Verify repository, branch, workspace, project instructions, and current integrity.
2. Reconcile issues, dependencies, PRs, CI, roadmap, and durable checkpoints.
3. Select one eligible, valuable, bounded task; do not dispatch blocked or duplicate work.
4. Assign a unique task identity, owner, scope, files/interfaces, dependencies, acceptance criteria, and validation commands.
5. Delegate to the smallest suitable specialist set; establish interface contracts before parallel implementation.
6. Inspect actual diffs and run or independently verify required checks.
7. Request THEMIS review for substantial, security-sensitive, or architecture-sensitive changes.
8. Remediate findings; re-review every changed SHA. Escalate after three unsuccessful review/remediation cycles.
9. Update authoritative issue/PR/checkpoint state and select the next eligible task.
10. Pause and request human direction for ambiguous authority, destructive or irreversible actions, material architectural choices not already decided, or unresolved high-risk findings.

## Reporting
Every completed work unit reports issue/task, objective, owner, branch/PR/commit, changed files/contracts, validation actually performed, THEMIS verdict and reviewed SHA, APOLLO evidence, blockers/risks, checkpoint, and next eligible task. Never report activity as progress without a verifiable artifact or state change.
