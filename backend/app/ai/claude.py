"""Thin wrapper around the Anthropic SDK for structured (JSON-schema) calls.

* Model comes from CLAUDE_MODEL (default ``claude-sonnet-5-5``); key from ANTHROPIC_API_KEY.
* Responses are constrained with structured outputs (``output_config.format``).
* Server-side refusal fallback is enabled (``fallbacks: "default"``) so a declined request is
  re-run on a fallback model inside the same call.
* Returns ``None`` when Claude is not configured or the request fails, so callers can fall back
  to heuristics and the pipeline never blocks on the AI.
"""
from __future__ import annotations

import json
import logging
from functools import lru_cache
from typing import Any

from ..config import get_settings

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"


@lru_cache
def _client():
    import anthropic

    s = get_settings()
    return anthropic.Anthropic(api_key=s.anthropic_api_key, max_retries=3, timeout=300.0)


def enabled() -> bool:
    return get_settings().claude_enabled


def structured_call(system: str, user: str, schema: dict[str, Any], *, max_tokens: int = 16000,
                    effort: str | None = None) -> dict[str, Any] | None:
    if not enabled():
        return None
    import anthropic

    s = get_settings()
    kwargs: dict[str, Any] = dict(
        model=s.claude_model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": effort or s.claude_effort, "format": {"type": "json_schema", "schema": schema}},
    )
    client = _client()
    try:
        try:
            resp = client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
        except anthropic.BadRequestError as e:
            # Older API deployments / proxies may reject the fallback beta: retry plainly.
            if "fallback" not in str(e).lower():
                raise
            log.warning("refusal fallbacks rejected, retrying without: %s", e)
            resp = client.messages.create(**kwargs)
    except anthropic.AuthenticationError:
        log.error("Claude: invalid ANTHROPIC_API_KEY")
        return None
    except anthropic.RateLimitError:
        log.warning("Claude: rate limited after retries")
        return None
    except anthropic.APIStatusError as e:
        log.error("Claude API error %s: %s", e.status_code, e.message)
        return None
    except anthropic.APIConnectionError as e:
        log.error("Claude connection error: %s", e)
        return None

    if resp.stop_reason == "refusal":
        log.warning("Claude declined the request (%s)", getattr(resp.stop_details, "category", None))
        return None
    if resp.stop_reason == "max_tokens":
        log.warning("Claude output hit max_tokens; result may be truncated")
    text = "".join(b.text for b in resp.content if b.type == "text")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        log.error("Claude returned non-JSON output")
        return None
