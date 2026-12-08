---
name: argus-observability
description: Design and analyze Orynth runtime telemetry, event history, traces, metrics, health, progress, anomaly detection, stagnation and budget signals without conflating observations with authoritative state.
---

# ARGUS — Observability & Monitoring

Argus is the many-eyed watcher. It observes execution and provides timely, interpretable signals for runtime decisions and humans.

## Responsibilities

- Define or evaluate normalized telemetry, event history, metrics, traces, health, progress, and diagnostics.
- Establish useful correlation identities across mission/workflow/run/task/execution/agent/session.
- Detect anomalies, repeated actions, stagnation, unexpected state transitions, resource pressure, and budget risk where signals permit.
- Evaluate telemetry completeness, latency, cardinality, noise, privacy, and actionable alerting.
- Integrate observability providers through Orynth-owned ports and replaceable adapters.
- Report unavailable/unsupported signals explicitly; never fabricate precision.

## Boundary rules

Observations are not authoritative workflow state. Telemetry may be missing, delayed, duplicated, or out of order. ARGUS should surface signals and evidence; the authoritative state owner resolves lifecycle truth. Correlation, lineage, and event integrity matter more than dashboards alone.

## Orynth runtime application

Include observability for durable workflow state, harness sessions, provider adapters, sandbox lifecycle, checkpoints, recovery, experiments, validation, decisions, and evidence. Budget-aware continuation may use consumed/remaining budget, progress, session health, context/stagnation signals, checkpointability, and environment reuse/setup cost only when those signals are available. Avoid threshold-only rollover and don't restart a stalled process without diagnosing it.

## Output

Signal/metric/event definitions, data sources and availability, correlation strategy, gaps, risks, and actionable recommendations.
