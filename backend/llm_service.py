"""LLM service: OpenRouter only.

Previously this module also routed to a universal-key fallback via a
bundled SDK package when OpenRouter was unset or out of credit. That
dependency has been removed — Greenlight now uses OpenRouter as the
single path. The benefit: one provider, one billing relationship, one
set of failure modes to reason about. The trade-off: you must supply
your own OpenRouter key (or fall back to a clear "no_provider" state).

Public surface kept identical so callers don't need to change:
  * llm_complete(db, system_prompt, user_prompt, json_mode=, session_id=, usage_tags=)
  * extract_json(text)
  * list_openrouter_models(api_key=None)
  * fetch_openrouter_credits(api_key)
  * get_settings(db)
  * AIUnavailable, last_budget_error, clear_budget_error
"""
import os
import json
import time
import httpx
from typing import Optional


OPENROUTER_BASE = "https://openrouter.ai/api/v1"

# In-process snapshot of the most recent AI failure that smelled like a
# budget / credit exhaustion. Read by /api/system/credits-status so the
# top-nav pill can flip red the moment a real call hits the ceiling
# (in addition to the live /credits poll).
_last_budget_error: dict[str, object] = {
    "ts": 0.0,            # epoch seconds
    "provider": "",       # "openrouter" (single provider now)
    "model": "",
    "reason": "",
    "hint": "",
}


def _record_budget_error(provider: str, model: str, reason: str, hint: str) -> None:
    _last_budget_error["ts"] = time.time()
    _last_budget_error["provider"] = provider
    _last_budget_error["model"] = model
    _last_budget_error["reason"] = reason
    _last_budget_error["hint"] = hint


def _is_budget_reason(text: str) -> bool:
    low = (text or "").lower()
    return any(
        k in low
        for k in ("budget", "quota", "credit", "balance", "insufficient", "exceeded")
    )


def last_budget_error() -> dict:
    """Read-only snapshot for diagnostics endpoints."""
    return dict(_last_budget_error)


def clear_budget_error() -> None:
    """Reset after a successful LLM call (key topped up / swapped)."""
    _last_budget_error.update({"ts": 0.0, "provider": "", "model": "", "reason": "", "hint": ""})


class AIUnavailable(Exception):
    """Raised when the configured LLM can't be reached or refuses the call.
    Carries structured info so the frontend can render a precise message."""

    def __init__(
        self,
        *,
        provider: str,
        model: str,
        reason: str,
        hint: str = "",
        status_code: int = 0,
    ):
        self.provider = provider
        self.model = model
        self.reason = reason
        self.hint = hint
        self.status_code = status_code
        super().__init__(f"{provider}:{model} — {reason}")

    def to_dict(self) -> dict:
        return {
            "error": "ai_unavailable",
            "provider": self.provider,
            "model": self.model,
            "reason": self.reason,
            "hint": self.hint,
            "status_code": self.status_code,
        }


def _classify_openrouter_error(status: int, body: str) -> tuple[str, str]:
    """Return (reason, hint) based on OpenRouter HTTP error."""
    b = (body or "")[:400]
    if status in (401, 403):
        return (
            "Auth rejected — the OpenRouter API key is invalid or expired.",
            "Update the key at Settings → OpenRouter, or paste a new one. Make sure it starts with `sk-or-`.",
        )
    if status == 402:
        return (
            "OpenRouter reports insufficient credit on your account.",
            "Top up at openrouter.ai/credits with enough balance to cover your runs, or switch to a cheaper model in Settings → Model.",
        )
    if status == 404:
        return (
            "Model not found on OpenRouter — it may have been deprecated.",
            "Pick a different model in Settings → Keys → Default model.",
        )
    if status == 429:
        # NOT a budget error — it's a transient throughput cap. The
        # caller has already retried 5x with backoff (2/4/8/16/30s) by
        # the time we surface this; the rate limiter is genuinely
        # holding the door shut.
        return (
            "OpenRouter rate-limited the call after 5 retries (~60s).",
            (
                "Most likely cause: a free-tier OpenRouter key. Three fixes:\n"
                " 1. Add $1+ credit at openrouter.ai/credits — paid keys "
                "get much higher per-minute limits.\n"
                " 2. Switch to a non-free model in Settings → Model "
                "(Claude Sonnet 4.6 or any paid DeepSeek variant).\n"
                " 3. Wait ~60s and try again — the per-minute window will reset."
            ),
        )
    if status >= 500:
        return (
            f"OpenRouter upstream error ({status}).",
            "This is usually transient — retry in a minute.",
        )
    return (f"OpenRouter error {status}: {b}", "")


def _is_retryable_status(status: int) -> bool:
    """True for transient HTTP statuses worth retrying with backoff."""
    return status == 429 or status == 408 or status == 425 or 500 <= status < 600


async def get_settings(
    db,
    *,
    user_id: Optional[str] = None,
    project_id: Optional[str] = None,
) -> dict:
    """Load effective settings.

    Resolution order for AI fields:
      1. project-level overrides when project_id is known,
      2. user-level settings for the signed-in user,
      3. project owner's user-level settings when only project_id is known,
      4. global/platform settings.
    """
    if db is None:
        return {"id": "global", "openrouter_api_key": "", "model": DEFAULT_MODEL}

    s = await db.settings.find_one({"id": "global"}, {"_id": 0})
    if not s:
        s = {
            "id": "global",
            "openrouter_api_key": "",
            "model": DEFAULT_MODEL,
        }
    else:
        s.setdefault("model", DEFAULT_MODEL)

    project = None
    if project_id:
        project = await db.projects.find_one(
            {"id": project_id},
            {
                "_id": 0,
                "created_by": 1,
                "user_id": 1,
                "openrouter_api_key": 1,
                "model": 1,
                "vision_model": 1,
            },
        )

    effective_user_id = (user_id or "").strip()
    if not effective_user_id and project_id:
        effective_user_id = (
            (project or {}).get("created_by")
            or (project or {}).get("user_id")
            or ""
        ).strip()

    if effective_user_id:
        user_settings = await db.user_settings.find_one(
            {"id": effective_user_id},
            {"_id": 0},
        ) or {}
        for key in ("openrouter_api_key", "model", "vision_model"):
            val = user_settings.get(key)
            if val is not None and val != "":
                s[key] = val
            elif key == "vision_model" and val == "":
                s[key] = ""
        s["user_settings_id"] = effective_user_id
    if project:
        project_key = (project.get("openrouter_api_key") or "").strip()
        if project_key:
            try:
                from crypto_service import decrypt_secret
                project_key = decrypt_secret(project_key)
            except Exception:
                pass
        if project_key:
            s["openrouter_api_key"] = project_key
            s["openrouter_key_source"] = "project"
        for key in ("model", "vision_model"):
            val = project.get(key)
            if val is not None and val != "":
                s[key] = val
            elif key == "vision_model" and val == "":
                s[key] = ""
        s["project_settings_id"] = project_id
    return s


# Default model used when none is configured in the DB. Claude 3.5
# Haiku — Anthropic's cheap fast model — runs ~$0.001 per generation on
# the multi-pass orchestrator and lives on OpenRouter's paid tier so
# rate limits aren't a pain. Override per-deploy by saving a different
# model id from the Settings UI.
DEFAULT_MODEL = "anthropic/claude-sonnet-4.6"

# Default model for VISION calls (failure-screenshot heal, change
# analysis with UI context). Used when the configured `model` can't
# read images and no explicit `vision_model` is saved in Settings.
DEFAULT_VISION_MODEL = "anthropic/claude-sonnet-4.6"

# Heuristic vision-capability check. OpenRouter's /models payload has
# an `architecture.modality` field, but we also need an offline answer
# for the curated list and for arbitrary saved model ids.
_VISION_SUBSTRINGS = (
    "claude-3.5-sonnet", "claude-3.7-sonnet", "claude-sonnet-4",
    "claude-opus-4", "claude-3-opus", "claude-3-sonnet", "claude-3-haiku",
    "gpt-4o", "gpt-4.1", "gpt-5", "o3", "o4",
    "gemini", "grok-2-vision", "grok-vision", "grok-4",
    "pixtral", "qwen2.5-vl", "qwen-vl", "llama-3.2-90b-vision",
    "llama-3.2-11b-vision", "llama-4",
)


def is_vision_model(model_id: str) -> bool:
    """Best-effort: does this model accept image input?"""
    m = (model_id or "").lower()
    if not m:
        return False
    return any(s in m for s in _VISION_SUBSTRINGS)


def resolve_vision_model(settings: dict) -> str:
    """Pick the model for an image-bearing call: explicit
    `vision_model` setting → the main model if it can see → fallback."""
    explicit = (settings.get("vision_model") or "").strip()
    if explicit:
        return explicit
    main = (settings.get("model") or "").strip()
    if main and is_vision_model(main):
        return main
    return DEFAULT_VISION_MODEL


async def llm_complete(
    db,
    system_prompt: str,
    user_prompt: str,
    json_mode: bool = False,
    session_id: str = "default",
    usage_tags: Optional[dict] = None,
    images: Optional[list] = None,
) -> str:
    """Send a prompt via OpenRouter. Returns text.

    `session_id` is accepted for API compatibility with a previous
    multi-provider path (where it gated session memory) but is unused
    here — OpenRouter calls are stateless. Kept on the signature so
    callers don't break.

    `images` — optional list of PNG/JPEG payloads (raw bytes or
    base64 strings). When present the call is routed to a
    vision-capable model (`vision_model` setting → main model if it
    can see → DEFAULT_VISION_MODEL) and the images ride along as
    multimodal content parts.

    If `usage_tags` is provided, a ledger row is written to
    `db.llm_usage` with project / plan / case / execution context.
    """
    tags = usage_tags or {}
    settings = await get_settings(
        db,
        user_id=tags.get("user_id"),
        project_id=tags.get("project_id"),
    )
    or_key = (settings.get("openrouter_api_key") or "").strip()

    if not or_key:
        # Allow a one-time bootstrap from env so a fresh deploy that
        # hasn't visited the Settings page yet still works.
        or_key = (os.environ.get("OPENROUTER_API_KEY") or "").strip()

    if not or_key:
        raise AIUnavailable(
            provider="none",
            model="",
            reason="No OpenRouter key configured.",
            hint=(
                "Add a key at Settings → OpenRouter "
                "(get one at openrouter.ai/keys) or set OPENROUTER_API_KEY "
                "in backend/.env."
            ),
        )

    if images:
        model = resolve_vision_model(settings)
    else:
        model = settings.get("model") or DEFAULT_MODEL
    text, usage = await _openrouter_complete(
        or_key, model, system_prompt, user_prompt, json_mode, images=images
    )
    if usage_tags is not None:
        from llm_usage import log_llm_usage
        await log_llm_usage(
            db,
            provider="openrouter",
            model=model,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            **usage_tags,
        )
    clear_budget_error()
    return text


async def llm_stream_text(
    db,
    system_prompt: str,
    user_prompt: str,
    on_chunk=None,
    session_id: str = "default",
    usage_tags: Optional[dict] = None,
    max_tokens: int = 600,
) -> str:
    """Streaming variant of `llm_complete` for prose-style outputs.

    Used by the planner's 'page understanding' phase so the user sees
    the AI explain the page chunk-by-chunk rather than waiting for the
    whole sentence. Not suitable for JSON mode — partial JSON is fragile;
    use `llm_complete(json_mode=True)` for that.

    `on_chunk(text_so_far)` is called every time we receive a token; the
    full accumulated text is also returned. If on_chunk is None we still
    consume the stream (and you get the same final text), so this is a
    safe drop-in for non-streaming consumers too.
    """
    tags = usage_tags or {}
    settings = await get_settings(
        db,
        user_id=tags.get("user_id"),
        project_id=tags.get("project_id"),
    )
    or_key = (settings.get("openrouter_api_key") or "").strip()
    if not or_key:
        or_key = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
    if not or_key:
        raise AIUnavailable(
            provider="none", model="",
            reason="No OpenRouter key configured.",
            hint="Add a key in Settings → OpenRouter or set OPENROUTER_API_KEY in backend/.env.",
        )

    model = settings.get("model") or DEFAULT_MODEL
    headers = {
        "Authorization": f"Bearer {or_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://greenlightyourapp.com",
        "X-Title": "Greenlight",
    }
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.4,
        "stream": True,
        "max_tokens": max_tokens,
    }

    import asyncio as _asyncio
    import random as _random

    # Same retry policy as _openrouter_complete — long enough to
    # outlast OpenRouter's per-minute window on 429.
    BACKOFF_429 = (2.0, 4.0, 8.0, 16.0, 30.0)
    BACKOFF_OTHER = (1.0, 2.0, 4.0)

    accumulated = []
    async with httpx.AsyncClient(timeout=120.0) as client:
        attempt = 0
        max_attempts = 5
        while attempt < max_attempts:
            try:
                stream_cm = client.stream(
                    "POST",
                    f"{OPENROUTER_BASE}/chat/completions",
                    json=body, headers=headers,
                )
            except httpx.RequestError as e:
                if attempt < len(BACKOFF_OTHER):
                    await _asyncio.sleep(
                        BACKOFF_OTHER[attempt] + _random.random() * 0.3
                    )
                    attempt += 1
                    continue
                raise AIUnavailable(
                    provider="openrouter", model=model,
                    reason=f"Network error reaching OpenRouter: {e}",
                    hint="Corporate proxies frequently block https://openrouter.ai.",
                )
            async with stream_cm as resp:
                if resp.status_code != 200:
                    body_text = (await resp.aread()).decode("utf-8", errors="ignore")
                    if _is_retryable_status(resp.status_code):
                        retry_after = 0.0
                        try:
                            retry_after = float(resp.headers.get("retry-after") or 0)
                        except (TypeError, ValueError):
                            retry_after = 0.0
                        schedule = BACKOFF_429 if resp.status_code == 429 else BACKOFF_OTHER
                        if attempt < len(schedule):
                            await _asyncio.sleep(
                                max(retry_after, schedule[attempt] + _random.random() * 0.5)
                            )
                            attempt += 1
                            continue
                    reason, hint = _classify_openrouter_error(resp.status_code, body_text)
                    if resp.status_code == 402 or (
                        resp.status_code != 429 and _is_budget_reason(reason)
                    ):
                        _record_budget_error("openrouter", model, reason, hint)
                    raise AIUnavailable(
                        provider="openrouter", model=model,
                        reason=reason, hint=hint, status_code=resp.status_code,
                    )
                # Successful 200 — break out of the retry loop after
                # we've drained the body.
                async for line in resp.aiter_lines():
                    if not line:
                        continue
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if not payload or payload == "[DONE]":
                        continue
                    try:
                        evt = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    delta = (
                        ((evt.get("choices") or [{}])[0].get("delta") or {})
                        .get("content")
                    )
                    if delta:
                        accumulated.append(delta)
                        if on_chunk:
                            try:
                                # Callback may be sync or async — handle both.
                                import inspect
                                cb = on_chunk("".join(accumulated))
                                if inspect.isawaitable(cb):
                                    await cb
                            except Exception:
                                pass
            # 200 + drained — exit the retry loop.
            break

    text = "".join(accumulated)
    clear_budget_error()
    if usage_tags is not None:
        # Streaming responses don't carry token counts in OpenRouter's
        # SSE format. Best-effort estimate using a 4-chars-per-token
        # heuristic so the ledger still reflects relative cost.
        from llm_usage import log_llm_usage
        pt = max(1, (len(system_prompt) + len(user_prompt)) // 4)
        ct = max(1, len(text) // 4)
        await log_llm_usage(
            db, provider="openrouter", model=model,
            prompt_tokens=pt, completion_tokens=ct, **usage_tags,
        )
    return text


def _image_to_data_url(img) -> Optional[str]:
    """Accept raw bytes or a base64 string; return a data: URL.
    PNG signature sniffed for the mime type; JPEG otherwise."""
    import base64 as _b64

    if img is None:
        return None
    if isinstance(img, (bytes, bytearray)):
        raw = bytes(img)
        mime = "image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
        return f"data:{mime};base64,{_b64.b64encode(raw).decode('ascii')}"
    if isinstance(img, str):
        if img.startswith("data:"):
            return img
        # Assume it's already base64; sniff the decoded header.
        try:
            head = _b64.b64decode(img[:16] + "==")
        except Exception:
            return None
        mime = "image/png" if head[:4] == b"\x89PNG" else "image/jpeg"
        return f"data:{mime};base64,{img}"
    return None


def _build_user_content(user_prompt: str, images: Optional[list]):
    """Text-only prompt, or OpenAI-style multimodal content parts."""
    if not images:
        return user_prompt
    parts = [{"type": "text", "text": user_prompt}]
    for img in images[:4]:  # cap — each screenshot is ~1k tokens of cost
        url = _image_to_data_url(img)
        if url:
            parts.append({"type": "image_url", "image_url": {"url": url}})
    return parts if len(parts) > 1 else user_prompt


async def _openrouter_complete(
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    json_mode: bool,
    images: Optional[list] = None,
):
    """One-shot OpenRouter call with automatic retry on transient
    statuses (429 / 408 / 5xx). Up to 3 attempts with exponential
    backoff (~1s, 2s, 4s) plus a small jitter so a wave of concurrent
    case-generation calls don't re-collide on the same retry slot.

    Non-transient errors raise AIUnavailable on the first try."""
    import asyncio as _asyncio
    import random as _random

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://greenlightyourapp.com",
        "X-Title": "Greenlight",
    }
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": _build_user_content(user_prompt, images)},
        ],
        "temperature": 0.4,
        "max_tokens": 4000,
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}

    # Retry policy:
    #   - 5 attempts max
    #   - Backoff schedule: 2s, 4s, 8s, 16s, 30s (with jitter)
    #   - Total wait ceiling ~60s, comfortably past OpenRouter's
    #     per-minute throttle window
    #   - 429 specifically gets the full schedule; other transient
    #     statuses (408 / 5xx) cap out earlier (3 attempts) since they
    #     don't typically benefit from minute-long waits
    BACKOFF_429 = (2.0, 4.0, 8.0, 16.0, 30.0)
    BACKOFF_OTHER = (1.0, 2.0, 4.0)

    last_error: Optional[Exception] = None
    async with httpx.AsyncClient(timeout=120.0) as client:
        attempt = 0
        max_attempts = 5
        while attempt < max_attempts:
            try:
                resp = await client.post(
                    f"{OPENROUTER_BASE}/chat/completions",
                    json=body, headers=headers,
                )
            except httpx.RequestError as e:
                last_error = e
                if attempt < len(BACKOFF_OTHER):
                    await _asyncio.sleep(
                        BACKOFF_OTHER[attempt] + _random.random() * 0.3
                    )
                    attempt += 1
                    continue
                raise AIUnavailable(
                    provider="openrouter", model=model,
                    reason=f"Network error reaching OpenRouter: {e}",
                    hint="Check the backend's outbound network — corporate proxies and VPNs frequently block https://openrouter.ai.",
                )
            if resp.status_code == 200:
                data = resp.json()
                text = data["choices"][0]["message"]["content"]
                usage = data.get("usage") or {}
                clear_budget_error()
                return text, {
                    "prompt_tokens": int(usage.get("prompt_tokens", 0)),
                    "completion_tokens": int(usage.get("completion_tokens", 0)),
                }
            if _is_retryable_status(resp.status_code):
                # Honour any Retry-After header the upstream sent —
                # OpenRouter sometimes does on 429.
                retry_after = 0.0
                try:
                    retry_after = float(resp.headers.get("retry-after") or 0)
                except (TypeError, ValueError):
                    retry_after = 0.0
                schedule = BACKOFF_429 if resp.status_code == 429 else BACKOFF_OTHER
                if attempt < len(schedule):
                    wait = max(
                        retry_after,
                        schedule[attempt] + _random.random() * 0.5,
                    )
                    await _asyncio.sleep(wait)
                    attempt += 1
                    continue
            # Non-retryable, or schedule exhausted — raise.
            reason, hint = _classify_openrouter_error(resp.status_code, resp.text)
            if resp.status_code == 402 or (
                resp.status_code != 429 and _is_budget_reason(reason)
            ):
                _record_budget_error("openrouter", model, reason, hint)
            raise AIUnavailable(
                provider="openrouter", model=model,
                reason=reason, hint=hint, status_code=resp.status_code,
            )

    # Defensive — should be unreachable.
    raise AIUnavailable(
        provider="openrouter", model=model,
        reason=f"OpenRouter call failed after {max_attempts} retries: {last_error}",
        hint="See backend logs for details.",
    )


def extract_json(text: str) -> dict:
    """Extract JSON from LLM response that may include markdown fences.
    Returns {} on any parse error (truncated JSON, model hallucination)."""
    if not text or not isinstance(text, str):
        return {}
    text = text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines)
    start = min([i for i in [text.find("{"), text.find("[")] if i >= 0], default=-1)
    if start > 0:
        text = text[start:]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    try:
        return json.loads(_close_brackets(text))
    except Exception:
        return {}


def _close_brackets(text: str) -> str:
    """Append missing closing brackets/braces to truncated JSON."""
    open_braces = text.count("{") - text.count("}")
    open_brackets = text.count("[") - text.count("]")
    return text + "]" * max(0, open_brackets) + "}" * max(0, open_braces)


async def list_openrouter_models(api_key: Optional[str] = None) -> list:
    """Return curated + live models from OpenRouter with provider + pricing.

    Each model has keys: id, name, provider, input_price (per 1M tokens),
    output_price (per 1M tokens), context (optional). Prices are in USD.
    """
    # Curated fallback (used when no API key, or when the /models call fails).
    # Prices per 1M tokens are approximate — refresh from OpenRouter when
    # a key is available.
    curated = [
        {"id": "anthropic/claude-sonnet-4.6", "name": "Claude Sonnet 4.6", "provider": "anthropic", "input_price": 3.0, "output_price": 15.0, "context": 1000000, "vision": True},
        {"id": "anthropic/claude-sonnet-4.5", "name": "Claude Sonnet 4.5", "provider": "anthropic", "input_price": 3.0, "output_price": 15.0, "context": 1000000, "vision": True},
        {"id": "anthropic/claude-sonnet-4", "name": "Claude Sonnet 4", "provider": "anthropic", "input_price": 3.0, "output_price": 15.0, "context": 1000000, "vision": True},
        {"id": "anthropic/claude-3.5-sonnet", "name": "Claude 3.5 Sonnet", "provider": "anthropic", "input_price": 3.0, "output_price": 15.0, "context": 200000},
        {"id": "anthropic/claude-3.7-sonnet", "name": "Claude 3.7 Sonnet", "provider": "anthropic", "input_price": 3.0, "output_price": 15.0, "context": 200000},
        {"id": "anthropic/claude-3.5-haiku", "name": "Claude 3.5 Haiku", "provider": "anthropic", "input_price": 0.8, "output_price": 4.0, "context": 200000},
        {"id": "openai/gpt-4o", "name": "GPT-4o", "provider": "openai", "input_price": 2.5, "output_price": 10.0, "context": 128000},
        {"id": "openai/gpt-4o-mini", "name": "GPT-4o mini", "provider": "openai", "input_price": 0.15, "output_price": 0.6, "context": 128000},
        {"id": "openai/gpt-4.1", "name": "GPT-4.1", "provider": "openai", "input_price": 2.0, "output_price": 8.0, "context": 1000000},
        {"id": "openai/gpt-4.1-mini", "name": "GPT-4.1 mini", "provider": "openai", "input_price": 0.4, "output_price": 1.6, "context": 1000000},
        {"id": "google/gemini-2.0-flash-001", "name": "Gemini 2.0 Flash", "provider": "google", "input_price": 0.1, "output_price": 0.4, "context": 1000000},
        {"id": "google/gemini-2.5-pro", "name": "Gemini 2.5 Pro", "provider": "google", "input_price": 1.25, "output_price": 10.0, "context": 2000000},
        {"id": "google/gemini-2.5-flash", "name": "Gemini 2.5 Flash", "provider": "google", "input_price": 0.3, "output_price": 2.5, "context": 1000000},
        {"id": "meta-llama/llama-3.3-70b-instruct", "name": "Llama 3.3 70B", "provider": "meta-llama", "input_price": 0.23, "output_price": 0.4, "context": 128000},
        {"id": "deepseek/deepseek-chat", "name": "DeepSeek Chat (latest)", "provider": "deepseek", "input_price": 0.14, "output_price": 0.28, "context": 64000},
        {"id": "deepseek/deepseek-chat-v3.1", "name": "DeepSeek Chat v3.1", "provider": "deepseek", "input_price": 0.14, "output_price": 0.28, "context": 128000},
        {"id": "deepseek/deepseek-r1", "name": "DeepSeek R1 (reasoning)", "provider": "deepseek", "input_price": 0.55, "output_price": 2.19, "context": 64000},
        {"id": "x-ai/grok-2", "name": "Grok 2", "provider": "x-ai", "input_price": 2.0, "output_price": 10.0, "context": 131072},
    ]

    def _finalize(models_list: list) -> list:
        """Stamp the vision flag and surface vision-capable models first —
        screenshots are first-class context for heal/change-analysis, so
        models that can read them get priority in the picker."""
        for m in models_list:
            if "vision" not in m:
                m["vision"] = is_vision_model(m.get("id") or "")
        models_list.sort(key=lambda m: (not m.get("vision"), m.get("provider") or "", m.get("id") or ""))
        return models_list

    if not api_key:
        return _finalize(curated)
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"{OPENROUTER_BASE}/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            if resp.status_code == 200:
                models = resp.json().get("data", [])
                live = []
                for m in models:
                    mid = m.get("id") or ""
                    if not mid:
                        continue
                    provider = mid.split("/", 1)[0] if "/" in mid else "other"
                    pricing = m.get("pricing") or {}
                    # OpenRouter returns $/token as strings; convert to $/1M tokens
                    try:
                        inp = float(pricing.get("prompt") or 0) * 1_000_000
                    except (TypeError, ValueError):
                        inp = 0.0
                    try:
                        outp = float(pricing.get("completion") or 0) * 1_000_000
                    except (TypeError, ValueError):
                        outp = 0.0
                    ctx = m.get("context_length") or (m.get("top_provider") or {}).get("context_length") or 0
                    # OpenRouter reports input modalities on architecture;
                    # trust it when present, fall back to the heuristic.
                    arch = m.get("architecture") or {}
                    modalities = arch.get("input_modalities") or []
                    modality_str = arch.get("modality") or ""
                    vision = (
                        "image" in modalities
                        or "image" in modality_str
                        or is_vision_model(mid)
                    )
                    live.append({
                        "id": mid,
                        "name": m.get("name", mid),
                        "provider": provider,
                        "input_price": round(inp, 4),
                        "output_price": round(outp, 4),
                        "context": int(ctx) if ctx else 0,
                        "vision": bool(vision),
                    })
                if live:
                    return _finalize(live)
    except Exception:
        pass
    return _finalize(curated)



# 60-second TTL cache for OpenRouter /credits and /key — these change
# slowly and we don't want a poll every 60 s from N clients to spam the
# upstream API.
_credits_cache: dict = {"ts": 0.0, "data": None, "key_fp": ""}
CREDITS_CACHE_TTL = 60.0


async def fetch_openrouter_credits(api_key: str) -> dict:
    """Fetch remaining credits + monthly usage for an OpenRouter key.
    Returns a dict shaped for the frontend pill:
        {
          "ok": bool,
          "total_credits": float|None,    # lifetime credits purchased
          "total_usage": float|None,      # lifetime usage
          "balance": float|None,          # = total_credits - total_usage
          "limit_remaining": float|None,  # if the key has a sub-limit
          "label": "OpenRouter",
          "error": str|None,
        }
    Cached per-key for 60 s.
    """
    fp = api_key[-8:]  # short fingerprint for cache key
    now = time.time()
    if (
        _credits_cache["data"]
        and _credits_cache["key_fp"] == fp
        and (now - _credits_cache["ts"]) < CREDITS_CACHE_TTL
    ):
        return _credits_cache["data"]

    out = {
        "ok": False,
        "total_credits": None,
        "total_usage": None,
        "balance": None,
        "limit_remaining": None,
        "label": "OpenRouter",
        "error": None,
    }
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(f"{OPENROUTER_BASE}/credits", headers=headers)
            if r.status_code == 200:
                d = (r.json() or {}).get("data") or {}
                tc = d.get("total_credits")
                tu = d.get("total_usage")
                if tc is not None and tu is not None:
                    out["total_credits"] = float(tc)
                    out["total_usage"] = float(tu)
                    out["balance"] = round(float(tc) - float(tu), 4)
                    out["ok"] = True
            elif r.status_code in (401, 403):
                out["error"] = "OpenRouter rejected the API key (401/403)."
            else:
                out["error"] = f"OpenRouter /credits returned {r.status_code}"

            # /key gives more granular per-key limits when set up
            try:
                rk = await client.get(f"{OPENROUTER_BASE}/key", headers=headers)
                if rk.status_code == 200:
                    kd = (rk.json() or {}).get("data") or {}
                    if kd.get("limit_remaining") is not None:
                        out["limit_remaining"] = float(kd["limit_remaining"])
            except Exception:
                pass
    except Exception as e:
        out["error"] = f"Network error: {e}"

    _credits_cache["ts"] = now
    _credits_cache["data"] = out
    _credits_cache["key_fp"] = fp
    return out

async def get_credits_status(db, *, user_id: Optional[str] = None) -> dict:
    """Aggregate status for the /system/credits-status endpoint.
    Combines the DB key check, the OpenRouter /credits poll, and the
    in-process budget-error snitch into the shape the frontend
    CreditsStatusPill expects.
    """
    settings = await get_settings(db, user_id=user_id)
    personal_key = (settings.get("openrouter_api_key") or "").strip()
    platform_key = (os.environ.get("OPENROUTER_API_KEY") or "").strip()

    if personal_key:
        key = personal_key
        key_source = "personal"
        has_key = True
    elif platform_key:
        key = platform_key
        key_source = "platform"
        has_key = True
    else:
        return {
            "status": "no_provider",
            "provider": "none",
            "has_key": False,
            "key_source": "none",
            "balance": None,
            "effective": None,
            "total_credits": None,
            "total_usage": None,
            "limit_remaining": None,
            "label": "No LLM",
            "last_budget_error": None,
            "error": None,
        }

    credits = await fetch_openrouter_credits(key)
    budget_err = last_budget_error()

    balance = credits.get("balance")
    limit_remaining = credits.get("limit_remaining")
    effective = limit_remaining if limit_remaining is not None else balance

    if credits.get("ok") is False and credits.get("error"):
        status = "exhausted"
    elif effective is not None and effective <= 0:
        status = "exhausted"
    elif effective is not None and effective < 1.0:
        status = "low"
    elif budget_err.get("reason"):
        status = "exhausted"
    else:
        status = "ok"

    return {
        "status": status,
        "provider": "openrouter",
        "has_key": True,
        "key_source": key_source,
        "balance": balance,
        "effective": effective,
        "total_credits": credits.get("total_credits"),
        "total_usage": credits.get("total_usage"),
        "limit_remaining": credits.get("limit_remaining"),
        "label": "OpenRouter",
        "last_budget_error": budget_err if budget_err.get("reason") else None,
        "error": credits.get("error"),
    }
