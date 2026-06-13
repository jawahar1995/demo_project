"""Phase 1 — Plan-level shared variables + dependency-aware case ordering.

This module owns three responsibilities, kept deliberately small so the
test_runner can import and unit-test them in isolation:

1. **Generator tokens** — `{{ts}}`, `{{rand6}}`, `{{uuid8}}`, etc. — resolved
   once per execution into a `shared_context` dict.
2. **Dependency graph** — given a flat list of cases, build the effective
   `depends_on` graph (explicit + inferred from `produces`/`consumes`) and
   return a topological order. Detects cycles and returns skipped sets when
   a producer is missing.
3. **Sensitive-var masking** — the materialised context gets surfaced in
   the execution UI; any var whose *name* smells like a password/secret
   is masked so it's not copy-pasteable from the page.
"""
from __future__ import annotations

import logging
import re
import secrets
import string
import time
import uuid
from collections import defaultdict, deque
from typing import Any

logger = logging.getLogger("greenlight.shared_vars")

_TOKEN_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")

# Var-name heuristics: anything that looks like a password/secret/token/key
# gets masked when surfaced to the UI. Deliberate superset of the redactor's
# logic — this runs ONCE per exec start on a handful of keys, so cost is nil.
_SENSITIVE_NAME_RE = re.compile(
    r"(password|passwd|pwd|secret|token|api[_-]?key|auth|credential|session|cookie)",
    re.IGNORECASE,
)


def _rand_alnum(n: int) -> str:
    alphabet = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(n))


def _resolve_generator_tokens(pattern: str) -> str:
    """Expand `{{ts}}`, `{{rand6}}`, etc. in a pattern string."""
    if not isinstance(pattern, str) or "{{" not in pattern:
        return pattern

    def repl(m: re.Match) -> str:
        tok = m.group(1).lower()
        if tok == "ts":
            return str(int(time.time()))
        if tok == "tsms":
            return str(int(time.time() * 1000))
        if tok == "uuid":
            return str(uuid.uuid4())
        if tok == "uuid8":
            return uuid.uuid4().hex[:8]
        if tok.startswith("rand"):
            try:
                n = int(tok[4:])
                if 1 <= n <= 64:
                    return _rand_alnum(n)
            except ValueError:
                pass
        # Unknown generator token — leave literal so the step fails loudly
        # if it actually meant to reference shared.<tok>.
        return m.group(0)

    return _TOKEN_RE.sub(repl, pattern)


def materialise_shared_vars(shared_vars_spec: dict | None) -> dict[str, str]:
    """Turn a plan-level `shared_vars` spec into a flat dict of concrete
    values, resolving all `source:"generate"` patterns once per execution.

    Spec shape:
        {
          "signup_email":    {"source": "generate", "pattern": "qa_{{ts}}@x.test"},
          "signup_password": {"source": "generate", "pattern": "Pw!{{rand8}}"},
          "captured_token":  {"source": "runtime"}
        }

    `runtime` vars are pre-declared but left empty — they get populated by
    future `capture` step actions (Phase 2). Unknown `source` values are
    ignored with a log line (forward-compat with richer Phase 2/3 sources).
    """
    out: dict[str, str] = {}
    if not shared_vars_spec or not isinstance(shared_vars_spec, dict):
        return out
    for name, spec in shared_vars_spec.items():
        if not isinstance(spec, dict):
            continue
        source = (spec.get("source") or "").lower()
        if source == "generate":
            pattern = spec.get("pattern") or ""
            out[name] = _resolve_generator_tokens(pattern)
        elif source == "runtime":
            # Placeholder — capture actions will fill this in Phase 2.
            out[name] = ""
        elif source == "literal":
            out[name] = str(spec.get("value") or "")
        else:
            logger.debug("Unknown shared_vars source %r for %s", source, name)
    return out


def mask_shared_context_for_ui(shared_context: dict[str, str]) -> dict[str, dict]:
    """Return a UI-safe view of the materialised context. Each entry is
    `{ "value": str, "sensitive": bool, "preview": str }` so the frontend
    can render passwords masked by default and reveal on click.
    """
    out: dict[str, dict] = {}
    for name, value in (shared_context or {}).items():
        sensitive = bool(_SENSITIVE_NAME_RE.search(name))
        preview = value
        if sensitive and value:
            preview = "•" * min(max(len(value), 4), 10)
        out[name] = {
            "value": value,
            "sensitive": sensitive,
            "preview": preview,
        }
    return out


# ---------------------------------------------------------------------------
# Dependency graph / topological ordering
# ---------------------------------------------------------------------------

def _flatten_cases_with_meta(plan: dict) -> list[dict]:
    """Walk plan.modules → groups → cases and return a flat list preserving
    each case's original module/group names + its produces/consumes/depends_on."""
    out = []
    for mod in plan.get("modules", []) or []:
        for grp in mod.get("groups", []) or []:
            for case in grp.get("cases", []) or []:
                out.append({
                    "case_id": case.get("id"),
                    "case_name": case.get("name"),
                    "module_name": mod.get("name"),
                    "group_name": grp.get("name"),
                    "steps": case.get("steps") or [],
                    "priority": case.get("priority", "medium"),
                    "tags": case.get("tags") or [],
                    "datasets": case.get("datasets") or [],
                    "semantic_role": case.get("semantic_role"),
                    "produces": list(case.get("produces") or []),
                    "consumes": list(case.get("consumes") or []),
                    "depends_on": list(case.get("depends_on") or []),
                })
    return out


def build_effective_dependencies(cases: list[dict]) -> tuple[dict[str, set[str]], dict[str, list[str]]]:
    """Return (effective_deps, missing_producers).

    effective_deps[case_id] = set of case_ids this case depends on (union of
    explicit `depends_on` + inferred producers of every var in `consumes`).

    missing_producers[case_id] = list of var names this case consumes that
    no case produces — emitted for UI warnings; they're NOT fatal.
    """
    by_id: dict[str, dict] = {c["case_id"]: c for c in cases if c.get("case_id")}
    producer_of: dict[str, list[str]] = defaultdict(list)
    for c in cases:
        for var in c.get("produces") or []:
            producer_of[var].append(c["case_id"])

    effective: dict[str, set[str]] = {}
    missing: dict[str, list[str]] = {}
    for c in cases:
        cid = c["case_id"]
        deps: set[str] = set()
        # Explicit edges (only keep if they reference a real case)
        for d in c.get("depends_on") or []:
            if d in by_id and d != cid:
                deps.add(d)
        # Inferred from consumes → producers
        miss: list[str] = []
        for var in c.get("consumes") or []:
            producers = producer_of.get(var) or []
            real_producers = [p for p in producers if p != cid]
            if not real_producers:
                miss.append(var)
            deps.update(real_producers)
        effective[cid] = deps
        if miss:
            missing[cid] = miss
    return effective, missing


def topo_sort_cases(
    cases: list[dict], effective_deps: dict[str, set[str]]
) -> tuple[list[dict], list[str]]:
    """Return (ordered_cases, cycle_members).

    Uses Kahn's algorithm. If a cycle is present, ordered_cases contains the
    acyclic prefix and cycle_members lists case_ids involved in the cycle —
    the runner surfaces these as a hard failure so the user fixes the plan.
    A stable tiebreak preserves the original authoring order (matters for
    plans that have zero explicit deps — they run as-written).
    """
    by_id: dict[str, dict] = {c["case_id"]: c for c in cases if c.get("case_id")}
    index_of = {c["case_id"]: i for i, c in enumerate(cases) if c.get("case_id")}
    indeg: dict[str, int] = {cid: 0 for cid in by_id}
    rev: dict[str, list[str]] = defaultdict(list)
    for cid, deps in effective_deps.items():
        for d in deps:
            if d in by_id:
                indeg[cid] = indeg.get(cid, 0) + 1
                rev[d].append(cid)

    ready = sorted([cid for cid, d in indeg.items() if d == 0], key=lambda x: index_of[x])
    queue = deque(ready)
    ordered_ids: list[str] = []
    while queue:
        cid = queue.popleft()
        ordered_ids.append(cid)
        # Release downstream cases in their authoring order for stability
        children = sorted(rev.get(cid, []), key=lambda x: index_of[x])
        for child in children:
            indeg[child] -= 1
            if indeg[child] == 0:
                queue.append(child)

    cycle_members = [cid for cid in by_id if cid not in set(ordered_ids)]
    ordered = [by_id[cid] for cid in ordered_ids if cid in by_id]
    return ordered, cycle_members


def compute_skip_set(
    failed_case_id: str,
    effective_deps: dict[str, set[str]],
) -> set[str]:
    """Return every case_id that transitively depends on the given failed
    case. These must be marked `skipped` with reason 'upstream failed'."""
    # reverse-edges: for each case_id, who depends on it
    rev: dict[str, set[str]] = defaultdict(set)
    for cid, deps in effective_deps.items():
        for d in deps:
            rev[d].add(cid)
    to_visit = deque([failed_case_id])
    skipped: set[str] = set()
    while to_visit:
        cur = to_visit.popleft()
        for child in rev.get(cur, ()):
            if child not in skipped:
                skipped.add(child)
                to_visit.append(child)
    return skipped


# ---------------------------------------------------------------------------
# Substitution helper — extends the legacy {{var}} grammar with {{shared.*}}
# ---------------------------------------------------------------------------

_SUBST_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.\-]+)\s*\}\}")


# ---------------------------------------------------------------------------
# Phase 2 — capture step helpers (pure functions, easy to unit test)
# ---------------------------------------------------------------------------

def extract_url_query(url: str, param: str) -> str | None:
    """Return the first value of `param` in the query-string of `url`,
    or None if the URL has no such param. Empty `param` returns None."""
    if not url or not param:
        return None
    try:
        from urllib.parse import urlparse, parse_qs
        qs = parse_qs(urlparse(url).query, keep_blank_values=True)
        vals = qs.get(param) or []
        return vals[0] if vals else None
    except Exception:
        return None


def extract_json_path(obj: Any, path: str) -> Any:
    """Resolve a dotted path against a JSON-shaped value.

    Supports:
      * dot-separated keys: `data.user.id`
      * numeric indices for arrays: `items.0.name`
      * leading `$.` (JSONPath-ish) — stripped
    Missing keys / out-of-range indices return None.
    """
    if obj is None:
        return None
    if not path:
        return obj
    raw = path.strip()
    if raw.startswith("$."):
        raw = raw[2:]
    elif raw == "$":
        return obj
    cur: Any = obj
    for part in raw.split("."):
        if part == "":
            continue
        if isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(cur, dict):
            if part in cur:
                cur = cur[part]
            else:
                return None
        else:
            return None
    return cur


def find_response_in_buffer(buffer: list, url_pattern: str) -> dict | None:
    """Return the most recent buffered response whose URL contains
    `url_pattern` (substring match). Buffer entries are expected to be
    `{url, status, json?, text?}` dicts.
    """
    if not buffer or not url_pattern:
        return None
    for entry in reversed(buffer):
        if not isinstance(entry, dict):
            continue
        if url_pattern in (entry.get("url") or ""):
            return entry
    return None


def apply_capture_regex(value: Any, regex: str | None) -> Any:
    """If `regex` is provided, run re.search and return group(1) if a
    capture group exists, otherwise group(0). Returns None on no-match.
    Non-string values are stringified before matching.
    """
    if not regex:
        return value
    if value is None:
        return None
    s = value if isinstance(value, str) else str(value)
    try:
        m = re.search(regex, s)
    except re.error:
        return None
    if not m:
        return None
    if m.groups():
        return m.group(1)
    return m.group(0)


def coerce_capture_value(value: Any) -> str:
    """Capture results that flow into shared_context must be strings (so
    `{{shared.foo}}` substitution works trivially). Convert structured
    values to compact JSON; None becomes empty string.
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float, bool)):
        return str(value)
    try:
        import json as _json
        return _json.dumps(value, separators=(",", ":"))
    except Exception:
        return str(value)


def substitute_with_shared(
    text: str,
    local_vars: dict,
    shared_context: dict,
    env_vars: dict | None = None,
) -> str:
    """Substitute `{{var}}` / `{{shared.var}}` / `{{env.KEY}}` references.

    Resolution order:
      1. `{{shared.foo}}` → shared_context["foo"]   (runtime captures)
      2. `{{env.KEY}}`    → env_vars["KEY"]         (project constants)
      3. `{{foo}}`        → local_vars["foo"]       (case dataset row)

    Unknown refs are left literal so the failing step says exactly
    what's missing — never silently expanded to ''.
    """
    if not isinstance(text, str) or "{{" not in text:
        return text

    def repl(m: re.Match) -> str:
        key = m.group(1)
        if key.startswith("shared."):
            var = key[len("shared."):]
            v = (shared_context or {}).get(var)
            if v not in (None, ""):
                return str(v)
            if env_vars:
                env_key = var.upper()
                if env_key in env_vars:
                    return str(env_vars[env_key])
            return m.group(0)
        if key.startswith("env."):
            var = key[len("env."):]
            v = (env_vars or {}).get(var)
            return str(v) if v not in (None, "") else m.group(0)
        v = (local_vars or {}).get(key)
        if v is not None:
            return str(v)
        gen = _resolve_generator_tokens(m.group(0))
        if gen != m.group(0):
            return gen
        return m.group(0)

    return _SUBST_RE.sub(repl, text)
