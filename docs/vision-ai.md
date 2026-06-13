# Vision AI — screenshot-grounded healing & fixes

When a step fails, Greenlight captures the page state — including a
screenshot. Since v1.1.0, that screenshot rides along on the AI calls
that try to fix the failure, routed to a **vision-capable model**, so
the rewrite is grounded in what the page actually looked like instead
of a text dump alone.

## Where vision is used

| Surface | What the model sees |
|---|---|
| AI selector heal (self-heal layer 2) | failed selector(s), error, visible text, **failure screenshot** |
| Full case regeneration (self-heal layer 3) | failure context + **failure screenshot** |
| Fix-with-AI (manual, dry-run + apply) | failure context + the latest failed run's screenshot |

Vision calls fire **only on failure paths**, attach at most a few
images, and are logged to the LLM usage ledger like every other call.
If the screenshot is unavailable (e.g. S3-only artifact storage), the
text-only flow still works.

## Choosing the model

Settings → **AI & Model → Vision model**:

- **Auto (recommended)** — uses your main model if it can read images,
  otherwise the platform default (`anthropic/claude-3.5-sonnet`).
- Or pick any vision-capable model explicitly. The model picker lists
  vision-capable models **first** and the Settings API reports
  `effective_vision_model` so you always know what an image-bearing
  call will use.

Saved as `vision_model` in global settings (`PUT /api/settings`).
Everything goes through your own OpenRouter key — vision included.
