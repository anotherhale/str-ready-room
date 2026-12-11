#!/usr/bin/env python
"""Sanitised live check for the OpenHands ASK GOOSE adapter.

This is deliberately *not* part of pytest/CI: it needs a live OpenHands LLM API
key and makes one network call.  Run it only with an operator-supplied key:

    READY_ROOM_OPENHANDS_API_KEY=sk-... \
      python scripts/live_openhands_chat_check.py

The output contains the model id, provider state, timing, finish reason, and a
short answer excerpt.  It never prints the key, request headers, or raw vendor
payloads.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.ai.providers.openhands import OpenHandsJevProvider  # noqa: E402
from app.application.ports.ai import (  # noqa: E402
    ChatMessage,
    ChatRequest,
    JevProviderError,
)

PROMPT = "In one sentence, explain what a readiness report is for a naval squadron."


def main() -> int:
    key = os.environ.get("READY_ROOM_OPENHANDS_API_KEY") or os.environ.get("OPENHANDS_LLM_API_KEY")
    model = os.environ.get("READY_ROOM_JEV_MODEL", "openhands/deepseek-v4.1-flash")
    timeout = float(os.environ.get("READY_ROOM_JEV_TIMEOUT_SECONDS", "30"))
    effort = os.environ.get("READY_ROOM_JEV_REASONING_EFFORT", "none")

    if not key:
        print("No OpenHands LLM API key in READY_ROOM_OPENHANDS_API_KEY/OPENHANDS_LLM_API_KEY.")
        return 2

    provider = OpenHandsJevProvider(
        model=model,
        api_key=key,
        timeout_seconds=timeout,
        reasoning_effort=effort,
    )
    print(f"model={provider.name}")
    print(f"available={provider.available}")
    if not provider.available:
        print(f"detail={provider.status_detail}")
        return 1

    request = ChatRequest(
        messages=(ChatMessage(role="user", content=PROMPT),),
        max_output_tokens=120,
        timeout_seconds=timeout,
    )
    started = time.time()
    try:
        response = provider.complete(request)
    except JevProviderError as exc:
        print(f"error={type(exc).__name__}: {exc}")
        return 1
    elapsed = time.time() - started
    excerpt = " ".join(response.message.content.split())[:240]
    print(f"elapsed_seconds={elapsed:.2f}")
    print(f"finish_reason={response.finish_reason}")
    print(f"usage={dict(response.usage)}")
    print(f"answer_excerpt={excerpt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
