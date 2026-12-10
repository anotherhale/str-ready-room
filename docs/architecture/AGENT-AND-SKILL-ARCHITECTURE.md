# Agent & Skill Architecture

## Purpose
The Pantheon provides reusable specialist capabilities and a coordination model for engineering work in STR Ready Room. Greek names are mnemonic identities, not hard-coded runtime components, permission roles, or guarantees that every capability must run as a separate autonomous process. Skills may be invoked by OpenHands or another compatible harness.

## Roles
- **ATHENA — Coordination:** reconciles repository and backlog state, plans and prioritizes work, delegates bounded tasks, prevents conflicts, integrates results, maintains checkpoints, and keeps approved work moving.
- **THEMIS — Independent review:** performs read-only, adversarial review of exact commits/PR heads; evaluates requirements, architecture, security, correctness, tests, and evidence.
- **METIS — Planning:** decomposes objectives, dependencies, options, risks, and delivery sequences.
- **HEPHAESTUS — Engineering:** implements bounded production work and conducts reproducible coding exercises, prototypes, refactoring experiments, and technical investigations.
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
- Skills do not independently grant authority. The repository owner explicitly delegates conditional PR merge authority to ATHENA in `.agents/skills/athena-coordination/SKILL.md` and the Pantheon controls in `AGENTS.md`; this does not authorize deployment, production changes, destructive actions, privilege changes, or policy changes.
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
9. Apply ATHENA's exact-SHA merge gate only after required CI passes, APOLLO accepts, and THEMIS independently approves; verify post-merge health.
10. Update authoritative issue/PR/checkpoint state and select the next eligible task.
11. Pause and request human direction for ambiguous authority, destructive or irreversible actions, material architectural choices not already decided, or unresolved high-risk findings.

## Reporting
Every completed work unit reports issue/task, objective, owner, branch/PR/commit, changed files/contracts, validation actually performed, THEMIS verdict and reviewed SHA, APOLLO evidence, blockers/risks, checkpoint, and next eligible task. Never report activity as progress without a verifiable artifact or state change.

## Conditional PR merge delegation

The owner delegates routine PR merge authority to ATHENA only when **all nine** conditions in the ATHENA skill's Merge gate are satisfied. In summary: every required CI check passes for the exact head SHA under the skill's required-check set, APOLLO returns `VERIFIED` for that exact SHA with complete evidence and no unresolved gap, THEMIS returns `APPROVE` or non-blocking `APPROVE_WITH_NOTES`, all acceptance criteria and review conditions are resolved, the PR is mergeable and not a draft, branch protection permits the merge, no owner hold or dependency restriction applies, and the repository-approved merge method is used. Any changed SHA requires fresh APOLLO verification and THEMIS review. ATHENA verifies the merge commit and post-merge CI. This delegation does not include production deployment, production changes, branch-protection changes, or organizational approvals.

Three supporting rules keep the gate from becoming vacuous:

- **Required checks come from the workflows, not the branch.** A change that should have triggered a workflow but reports no run fails closed. A path-filter exemption (for example docs/skills-only) is valid only when recorded on the PR with its reason.
- **Independence is operational.** APOLLO and THEMIS run in a session or context distinct from the implementer's and each posts its report on the PR with the full reviewed SHA. ATHENA does not author, edit, or paraphrase those reports.
- **The checkpoint path is canonical.** `docs/ATHENA-CHECKPOINT.md` is the ATHENA checkpoint; `docs/WINGMAN/CHECKPOINT.json` is the historical WINGMAN record.

### APOLLO verdict adapter

APOLLO owns its verdict vocabulary (`VERIFIED`, `VERIFIED_WITH_GAPS`, `NOT_VERIFIED`, `BLOCKED`); ATHENA does not modify it. The merge gate consumes APOLLO verdicts through one explicit adapter defined in `.agents/skills/athena-coordination/SKILL.md`:

| APOLLO verdict | ATHENA merge-gate interpretation |
|---|---|
| `VERIFIED` | `ACCEPT`, only when every acceptance criterion passes and the evidence is complete with no unresolved gap |
| `VERIFIED_WITH_GAPS` | Not accepted; resolve the gaps and obtain fresh verification of the resulting SHA |
| `NOT_VERIFIED` | `REJECT` |
| `BLOCKED` | `BLOCKED` |

The adapter is a translation, not a second verdict contract. ATHENA may not rename, reinterpret, or upgrade an APOLLO verdict, and `VERIFIED_WITH_GAPS` is never acceptance.

## ZEUS — Chief Architect & Adjudicator

ZEUS adjudicates architecture, project direction, issue/PR disposition, and cross-agent conflicts within explicitly delegated authority. It consults relevant Pantheon specialists, applies the governing-source hierarchy, records decisions and dissent, and directs ATHENA's follow-through. ZEUS is not a replacement for ATHENA's coordination role, THEMIS's independent read-only review, or APOLLO's independent verification.

ZEUS cannot override owner decisions, accepted ADRs or governance, security/authorization boundaries, or the repository's conditional merge delegation. It cannot waive exact-SHA review, verification, CI, branch protection, or other required gates. In this repository, existing ATHENA merge authorization and its exact conditions remain controlling; ZEUS adjudication alone never authorizes a merge, deployment, production change, destructive action, or policy change. Escalate owner-reserved or ambiguous authority decisions.
