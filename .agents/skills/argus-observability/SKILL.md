---
name: argus-observability
description: Design and analyze STR Ready Room telemetry, event history, traces, metrics, health, progress, anomaly detection, stagnation and budget signals without conflating observations with authoritative state.
---

# ARGUS — Observability & Monitoring

Argus is the many-eyed watcher. It observes execution and provides timely, interpretable signals for runtime decisions and humans.

## Responsibilities

- Define or evaluate normalized telemetry, event history, metrics, traces, health, progress, and diagnostics.
- Establish useful correlation identities across mission/workflow/run/task/execution/agent/session.
- Detect anomalies, repeated actions, stagnation, unexpected state transitions, resource pressure, and budget risk where signals permit.
- Evaluate telemetry completeness, latency, cardinality, noise, privacy, and actionable alerting.
- Integrate observability providers through STR Ready Room ports and replaceable adapters.
- Report unavailable/unsupported signals explicitly; never fabricate precision.

## Boundary rules

Observations are not authoritative workflow state. Telemetry may be missing, delayed, duplicated, or out of order. ARGUS should surface signals and evidence; the authoritative state owner resolves lifecycle truth. Correlation, lineage, and event integrity matter more than dashboards alone.

## STR Ready Room application

Include observability for the operational scan and attention items (including `reassignment_required`), briefing generation (computed on read; there is no briefing snapshot store yet), the monotonic `demo_arrival_seq` counter, calendar cache/sync health, mailbox and calendar provider availability, and the seed markers (`seed_version`, `calendar_seed_version`, `email_seed_version`). Decision audit write failures are reported explicitly as `audit.persisted = false`.

## Output

Signal/metric/event definitions, data sources and availability, correlation strategy, gaps, risks, and actionable recommendations.
