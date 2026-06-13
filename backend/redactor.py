"""Secret-redaction helper.

A cheap but effective server-side pipeline that strips known secret values
out of any string before it's persisted to Mongo (step logs, step_results
params, console lines, network traces, error messages).

Design constraints:
- Never mutate the original secret string dict — always return a fresh copy.
- Be permissive about what counts as a "secret": auth_password, auth_bearer_token,
  webhook_secret, openrouter_api_key, resend_api_key, environment creds, etc.
- Short/empty/ephemeral secrets (<4 chars) are skipped — they'd trigger
  too many false-positive replacements in unrelated text.
- Case-sensitive matching only. Passwords are always case-sensitive in
  practice; doing case-insensitive redaction would eat too many normal words.

Usage:
    from redactor import collect_project_secrets, redact

    secrets = await collect_project_secrets(db, project_id)
    safe_logs = [redact(line, secrets) for line in logs]
    safe_step_results = [redact_step_result(sr, secrets) for sr in step_results]
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Iterable, List

# Characters or shorter values are too likely to match unrelated text (e.g.
# a 3-char password would hit "the", "and", etc.). Raise this if you start
# seeing false-positives; lower it if you need to redact things like PINs.
MIN_SECRET_LEN = 4

# Fields inside an environment doc that hold credentials (Fernet-encrypted
# at rest but decrypted at runtime for injection into Playwright). These are
# the values we scan the logs for.
PROJECT_SECRET_FIELDS = (
    "auth_password",
    "auth_bearer_token",
    "webhook_secret",
    "openrouter_api_key",
    "resend_api_key",
    "github_token",
)


def _redact_string(s: str, secrets: Iterable[str]) -> str:
    if not s or not isinstance(s, str):
        return s
    out = s
    for v in secrets:
        if v and len(v) >= MIN_SECRET_LEN and v in out:
            # Mark with provenance so a reader knows something was redacted
            # (vs. just silently dropped).
            out = out.replace(v, "[REDACTED]")
    return out


def redact(value: Any, secrets: Iterable[str]) -> Any:
    """Recursively redact known secrets from a string, list, or dict.

    Scalars other than strings pass through unchanged. Inputs are deep-copied;
    we never mutate the caller's objects.
    """
    secret_list = [s for s in secrets if s and len(s) >= MIN_SECRET_LEN]
    if not secret_list:
        return value
    return _redact_deep(value, secret_list)


def _redact_deep(value: Any, secrets: List[str]) -> Any:
    if isinstance(value, str):
        return _redact_string(value, secrets)
    if isinstance(value, dict):
        return {k: _redact_deep(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_deep(v, secrets) for v in value]
    if isinstance(value, tuple):
        return tuple(_redact_deep(v, secrets) for v in value)
    return value


async def collect_project_secrets(db, project_id: str) -> List[str]:
    """Gather every plaintext credential value associated with a project so
    we can scrub them from logs.

    Reads:
      - project doc (auth_password, auth_bearer_token, webhook_secret, tokens)
      - every environment doc under that project (auth_password, bearer_token)
      - settings doc (openrouter_api_key, resend_api_key) — global, but a
        leaked key there is just as bad as a project-level one.

    All values are plaintext here because this helper is meant to be called
    *after* decryption, right before logs are written. Callers should pass
    the decrypted env/project doc, not the raw Mongo doc.
    """
    out: List[str] = []

    project = await db.projects.find_one({"id": project_id}, {"_id": 0})
    if project:
        out.extend(_extract_from(project, PROJECT_SECRET_FIELDS))

    async for env in db.environments.find({"project_id": project_id}, {"_id": 0}):
        out.extend(_extract_from(env, PROJECT_SECRET_FIELDS))

    settings = await db.settings.find_one({}, {"_id": 0})
    if settings:
        out.extend(_extract_from(settings, PROJECT_SECRET_FIELDS))

    # De-dupe while preserving order so longer secrets are scanned first
    # (prevents a shorter secret hiding inside a longer one from surviving).
    seen = set()
    unique: List[str] = []
    for v in sorted(out, key=len, reverse=True):
        if v and v not in seen:
            seen.add(v)
            unique.append(v)
    return unique


def _extract_from(doc: dict, fields: Iterable[str]) -> List[str]:
    vals: List[str] = []
    for f in fields:
        v = doc.get(f)
        if isinstance(v, str) and v.strip():
            vals.append(v)
    return vals


def redact_step_result(step_result: dict, secrets: Iterable[str]) -> dict:
    """Redact the `params` dict + top-level `error` / `resolved_selector` of a
    step_result entry. We keep action/status/description intact because those
    are metadata, not user-supplied.

    Two-layer defence:
      1. String match against the known-secret vault (env creds, API keys)
      2. Heuristic match on the step itself — if the action is fill/type and
         the selector/label/description looks like a password/token field,
         mask the value regardless of whether it's in the vault. Catches
         hardcoded passwords in test cases.
    """
    sr = deepcopy(step_result)
    vault = [s for s in secrets if s and len(s) >= MIN_SECRET_LEN]

    # Layer 1: vault-match redaction
    if "params" in sr:
        sr["params"] = redact(sr["params"], vault)
    for k in ("error", "resolved_selector", "selector"):
        if k in sr and isinstance(sr[k], str):
            sr[k] = _redact_string(sr[k], vault)

    # Layer 2: heuristic password-field detection
    if _step_looks_secret(sr) and isinstance(sr.get("params"), dict):
        params = sr["params"]
        for k in ("value", "text", "token", "password", "secret"):
            if isinstance(params.get(k), str) and params[k]:
                params[k] = "[REDACTED]"

    return sr


_SECRET_FILL_ACTIONS = {"fill", "type", "press_sequentially"}
_SECRET_SELECTOR_RE = None  # lazy-compiled below


def _step_looks_secret(step: dict) -> bool:
    """True if the step's action + selector/label look like a credential input.
    Uses the same heuristic as the UI-level masker so server + client agree."""
    import re as _re

    global _SECRET_SELECTOR_RE
    if _SECRET_SELECTOR_RE is None:
        _SECRET_SELECTOR_RE = _re.compile(
            r"password|pwd|\bpass\b|secret|\btoken\b|api[_-]?key",
            _re.IGNORECASE,
        )

    action = str(step.get("action") or "").lower()
    if action not in _SECRET_FILL_ACTIONS:
        return False
    params = step.get("params") or {}
    haystacks = [
        params.get("selector"),
        params.get("name"),
        params.get("label"),
        step.get("resolved_selector"),
        step.get("selector_used"),
        step.get("description"),
    ]
    return any(
        isinstance(h, str) and _SECRET_SELECTOR_RE.search(h) for h in haystacks
    )
