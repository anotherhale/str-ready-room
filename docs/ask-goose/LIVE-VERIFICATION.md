# ASK GOOSE live provider verification

Sanitized record of a live OpenHands SDK completion and a live ASK GOOSE request
against the synthetic demo dataset. Mocked CI tests are not evidence of live
inference; this record is kept separate from them.

## Environment

- Date: 2026-12-11
- Adapter: `OpenHandsJevProvider`
- SDK: `openhands-sdk 1.68.0`
- Model: `openhands/deepseek-v4.1-flash`
- Transport: OpenHands SDK `LLM.completion` through the OpenHands LLM proxy; no
  custom endpoint or OpenAI-compatible URL was used.
- Reasoning effort: `none` (the default for summarisation)
- Output budget: 4000 tokens

## Direct completion

The committed `scripts/live_openhands_chat_check.py` prompt ("In one sentence,
explain what a readiness report is for a naval squadron.") returned:

```text
model=openhands/deepseek-v4.1-flash
available=True
elapsed_seconds=1.09
finish_reason=stop
usage={'prompt_tokens': 41, 'completion_tokens': 40, 'cache_read_tokens': 0,
       'cache_write_tokens': 0, 'reasoning_tokens': 0,
       'context_window': 1000000, 'per_turn_token': 81}
```

The answer described a readiness report as a formal assessment of the unit's
ability to perform its assigned wartime mission across personnel, equipment,
training, maintenance, and logistics. No agent, tool, workspace, or shell was
constructed. `finish_reason` and `usage` are read from the SDK response's real
`raw_response`/`metrics` fields, not hardcoded defaults.

## End-to-end ASK GOOSE request

The application was started with `READY_ROOM_JEV_PROVIDER=openhands`, the
synthetic demo seed, and the live model. The demo question was:

> What are the biggest administrative and mission-support burdens across the
> squadron, and where should leadership focus first?

Sanitized result:

```text
status_available=True
status_provider=openhands/deepseek-v4.1-flash
status_provider_kind=live
http_status=200
provider=openhands/deepseek-v4.1-flash
provider_kind=live
available=True
grounded=True
citation_count=23
warnings=[]
```

The answer preserved the deterministic analysis' task counts, effort
qualifications ("planning estimates, not measured time"), and record citations.
It reported 25 of 30 open tasks (83%) and about 54.5 of 70 estimated hours
(78%) for administrative and mission-support work, with the mission-work count
and the concentration by category. The citation ids resolved to the same
authorised records the deterministic analyser uses. The API response was checked
to confirm the credential string did not appear in it.

## Reasoning-effort finding

The first live end-to-end attempt used the SDK's default `reasoning_effort=high`.
The model spent the entire output budget on reasoning and returned no final
answer (13,051 characters of reasoning, zero content), so the application
correctly fell back to the deterministic analyser. Re-running with
`reasoning_effort=none` produced a grounded live answer. The adapter therefore
defaults to `none` for this bounded explanation task.

## Deterministic baseline

The live request includes the deterministic analyser's answer as an
`DETERMINISTIC ANALYSIS` block before the authorised context envelope. The
system prompt treats that block as authoritative and asks the model to explain
it without recomputing or contradicting it. The end-to-end result above shows
the model preserving the baseline's 25/30 task count, 54.5/70 hour estimate, and
"planning estimates, not measured time" qualification.

## Credential and environment handling

The key was read at run time from the operator's local OpenHands profile using
the local profile cipher and was never committed, echoed, written to this
record, or included in the API response. The adapter sets
`LITELLM_MODE=PRODUCTION` before importing the SDK so LiteLLM does not load the
repository's `.env` at import time; the application's own configuration remains
authoritative. CI uses a mocked SDK factory and requires no live credential.

## Reproduction

- Direct completion: `python scripts/live_openhands_chat_check.py` with
  `READY_ROOM_OPENHANDS_API_KEY` (or `OPENHANDS_LLM_API_KEY`) set.
- End-to-end: run the app with the same variable and
  `READY_ROOM_JEV_PROVIDER=openhands`, then `POST /api/jev/ask` with the demo
  question. Without the key, the provider is reported unavailable and ASK GOOSE
  returns the deterministic analysis with an explicit warning.
