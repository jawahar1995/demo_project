# Agentic Automated QA — product direction (post–Wave 0)

Your goal: an **agent** that adds value across discovery, execution, failure, and reporting — not only NL plan authoring.

This aligns with **Strategy A** if we ship it as **explainable, self-hosted intelligence** (not a black-box recorder).

## Agent touchpoints (proposed Wave 1+ extensions)

| Phase | Agent job | Builds on |
|-------|-----------|-----------|
| **Discovery** | Summarize crawled surfaces, propose modules, flag auth/SSO blockers | `journey_crawler`, plan orchestrator |
| **Run** | Inline narration + heal rationale (already strong) | timeline V2, `semantic_locator`, root_cause |
| **Failure** | Cluster failures by root cause; suggest one fix for many cases | failure clusters, Fix-with-AI |
| **Report** | Executive summary: release readiness, top risks, flaky cases | `pdf_report`, `digest_service` |

## Wave 1 hooks (recommended first agent features)

1. **Post-run agent summary** — after execution completes, LLM generates 3–5 bullet “what happened” + “what to fix first” on execution detail (uses existing event bus + root_cause fields).
2. **Discovery brief** — after crawl, short markdown brief of flows found (feeds onboarding, not a new UI shell).
3. **Cluster narrative** — when ≥3 cases share a failure signature, one agent paragraph instead of N stack traces.

## Out of scope for agent v1

- Full autonomous exploration without URL (competes with breadth, high cost)
- Telemetry-from-prod test generation (`analysis/next-gen-features/`)
- Intent healing that rewrites flows without human approve

## Implementation note

Each agent feature should:

- Use existing OpenRouter settings + per-user rate limits
- Store prompts/output on execution/project docs (user-owned Mongo)
- Default to **propose** not **auto-commit** (personality: developer-trust)

Confirm which agent touchpoint to prioritize first when we start Wave 1.