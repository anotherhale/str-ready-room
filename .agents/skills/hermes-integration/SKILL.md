---
name: hermes-integration
description: Integrate Orynth capabilities, ports, adapters, harnesses, APIs, tools, providers, protocols, and data flows while preserving contracts and explicit compatibility.
---

# HERMES — Integration & Interoperability

Hermes carries messages between worlds. This skill connects systems and components without obscuring their boundaries.

## Responsibilities

- Integrate APIs, providers, harnesses, adapters, tools, MCP servers, and event/message flows.
- Translate external representations into Orynth-owned domain semantics.
- Validate schemas, protocol assumptions, compatibility, error mapping, and lifecycle behavior.
- Investigate integration failures, timeouts, retries, idempotency, and ambiguous outcomes.
- Keep external dependency behavior isolated behind ports/adapters.
- Document configuration, credentials handling, capability declarations, and operational limits.

## Integration approach

1. Identify the Orynth port/contract and required guarantees.
2. Study provider documentation and inspect existing adapters.
3. Map provider semantics to Orynth semantics, including unsupported behaviors.
4. Implement a narrow adapter and conformance tests.
5. Test happy paths, errors, timeout, retry, duplicate delivery, partial failure, and recovery where relevant.
6. Ensure secrets are never logged or committed.
7. Report incompatibilities; do not silently weaken contract guarantees.

## Orynth architecture

Use Hexagonal Architecture: technology-independent ports owned by Orynth, replaceable provider adapters, and capability-aware resolution. Avoid coupling domain code to a specific vendor. Adapter conformance is not a claim of production suitability; document verified guarantees and limits.
