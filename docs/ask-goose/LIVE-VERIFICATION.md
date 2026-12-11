# ASK GOOSE live provider verification

Sanitized record of a live OpenHands SDK completion and a live ASK GOOSE request
against the synthetic demo dataset. Mocked CI tests are not evidence of live
inference; this record is kept separate from them.

## Environment

- Date: 2026-12-11
- Adapter: `OpenHandsJevProvider`
- SDK: `openhands-sdk 1.66.0`
- Model: `openhands/deepseek-v4.1-flash`
- Transport: OpenHands SDK `LLM.completion` through the OpenHands LLM proxy; no
  custom endpoint or OpenAI-compatible URL was used.
- Reasoning effort: `none` (the default for summarisation)
- Output budget: 4000 tokens

## Direct completion

A text-only prompt ("Reply with exactly the single word READY.") returned
`READY` with `finish_reason=stop` in 1.1 s. No agent, tool, workspace, or shell
was constructed.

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
elapsed_seconds=11.28
provider=openhands/deepseek-v4.1-flash
provider_kind=live
available=True
grounded=True
citation_count=32
warnings=[]
```

The answer preserved the deterministic analysis' task counts, effort
qualifications ("planning estimates, not measured time"), and record citations.
The citation ids resolved to the same authorised records the deterministic
analyser uses. The API response was checked to confirm the credential string did
not appear in it.

## Reasoning-effort finding

The first live end-to-end attempt used the SDK's default `reasoning_effort=high`.
The model spent the entire output budget on reasoning and returned no final
answer (13,051 characters of reasoning, zero content), so the application
correctly fell back to the deterministic analyser. Re-running with
`reasoning_effort=none` produced a grounded live answer. The adapter therefore
defaults to `none` for this bounded explanation task.

## Credential handling

The key was read at run time from the operator's local OpenHands profile and was
never committed, echoed, written to this record, or included in the API
response. CI uses a mocked SDK factory and requires no live credential.

## Reproduction

- Direct completion: `python scripts/live_openhands_chat_check.py` with
  `READY_ROOM_OPENHANDS_API_KEY` (or `OPENHANDS_LLM_API_KEY`) set.
- End-to-end: run the app with the same variable and
  `READY_ROOM_JEV_PROVIDER=openhands`, then `POST /api/jev/ask` with the demo
  question. Without the key, the provider is reported unavailable and ASK GOOSE
  returns the deterministic analysis with an explicit warning.
