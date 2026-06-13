"""Discovery / plan-generation progress tracker.

Lets long-running AI jobs (discover-tests, generate-plan, auth-aware
crawl) publish phase / counter / journey-label updates that the
frontend can poll. The schema is intentionally tiny — one row per
project, upserted on every update — so the UI can show a stepped
progress card without us needing a queue / pub-sub system.

Schema (`discovery_jobs` collection, keyed by `project_id`):

    {
      "_id": <mongo>,
      "project_id":   "proj_...",
      "kind":         "discover" | "generate" | "auth_crawl",
      "phase":        "starting" | "fetching_snapshot" | "calling_llm"
                       | "crawling_pages" | "labelling_journeys"
                       | "shaping_modules" | "done" | "failed",
      "message":      "Crawling /employees/...",
      "phase_index":  2,
      "phase_total":  5,
      "journeys":     [
                        {"prefix": "checkout", "journey": "checkout",
                         "score": 5.5, "module_name": "Checkout"}
                      ],
      "modules_added":   2,
      "cases_added":     11,
      "started_at":      "2026-05-04T...",
      "updated_at":      "2026-05-04T...",
      "finished_at":     null,
      "error":           null,
      "model":           "deepseek/deepseek-chat",
    }

Frontend usage:
  GET /api/projects/{id}/discovery-status
  → returns the doc above (or {phase: "idle"} if nothing has ever run).

Backend usage (any async route doing AI work):

    from progress_tracker import progress

    async with progress(db, project_id, kind="discover", phases=[
        ("fetching_snapshot", "Crawling the live app"),
        ("calling_llm", "Asking AI to plan tests"),
        ("shaping_modules", "Organising modules"),
    ]) as track:
        await track.advance("fetching_snapshot")
        await fetch_page_snapshot(...)
        await track.advance("calling_llm", message="Calling deepseek/deepseek-chat")
        ...
        await track.add_journey({"prefix": "...", "journey": "checkout"})
        await track.advance("shaping_modules", message="Stamping IDs")
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# Default phase plans — used when the caller doesn't supply its own.
# Order matters; the UI renders them as a stepped progress strip.
PHASES: Dict[str, List[Tuple[str, str]]] = {
    "discover": [
        ("starting",            "Setting up"),
        ("fetching_snapshot",   "Reading the live page"),
        ("calling_llm",         "Asking the AI to plan tests"),
        ("shaping_modules",     "Stamping IDs and tags"),
        ("done",                "Done"),
    ],
    "auth_crawl": [
        ("starting",            "Setting up"),
        ("crawling_pages",      "Crawling post-login pages"),
        ("labelling_journeys",  "Identifying user journeys"),
        ("calling_llm",         "Generating cases per journey"),
        ("shaping_modules",     "Stamping IDs and tags"),
        ("done",                "Done"),
    ],
    # Multi-pass plan generation: 5 visible phases (inventory → page
    # understanding → test-area identification → case generation per
    # area → finalize). Each phase pushes structured data into the
    # progress doc (inventory dict, understanding string, areas list,
    # cases_by_area map) so the UI can render the AI's intermediate
    # thinking, not just a phase label. Labels are deliberately
    # human-flavoured — they read like a person describing what they're
    # doing, not a system describing its internals.
    "generate": [
        ("inventory",       "Looking at your page"),
        ("understanding",   "Reading it like a new user would"),
        ("identify_areas",  "Thinking about what users actually do here"),
        ("generate_cases",  "Writing the test scenarios"),
        ("finalizing",      "Tidying up your plan"),
        ("done",            "Done"),
    ],
}


class ProgressTracker:
    """Lightweight handle the caller uses to report phase changes.

    Methods are all `async` so we always go through Mongo (single source
    of truth); failures during a progress write are swallowed because
    losing a progress update should never fail the underlying AI job.
    """

    def __init__(
        self,
        db,
        project_id: str,
        kind: str,
        phases: Sequence[Tuple[str, str]],
    ):
        self._db = db
        self._project_id = project_id
        self._kind = kind
        # phases is a list of (phase_id, human_label)
        self._phases: List[Tuple[str, str]] = list(phases)
        self._phase_ids: List[str] = [p for p, _ in self._phases]
        self._journeys: List[Dict[str, Any]] = []
        self._counters: Dict[str, int] = {"modules_added": 0, "cases_added": 0}

    # ----- lifecycle -----

    async def _start(self) -> None:
        await self._safe_upsert(
            {
                "phase": "starting",
                "phase_index": 0,
                "phase_total": len(self._phases),
                "phases": [
                    {"id": pid, "label": lbl} for pid, lbl in self._phases
                ],
                "kind": self._kind,
                "message": (self._phases[0][1] if self._phases else "Working"),
                "journeys": [],
                "inventory": None,
                "understanding": "",
                "areas": [],
                "cases_by_area": {},
                "modules_added": 0,
                "cases_added": 0,
                "started_at": _now(),
                "updated_at": _now(),
                "finished_at": None,
                "error": None,
            },
            replace=True,
        )

    async def _finish(self, error: Optional[str] = None) -> None:
        update: Dict[str, Any] = {
            "phase": "failed" if error else "done",
            "finished_at": _now(),
            "updated_at": _now(),
            "message": (
                f"Failed: {error[:200]}" if error
                else "Done"
            ),
        }
        if error:
            update["error"] = error[:500]
            # On failure, flip every still-pending area to 'stopped' so
            # the UI doesn't render forever-spinners. We round-trip the
            # array because Mongo's positional $ across an embedded
            # array of dicts gets gnarly across upserts.
            try:
                doc = await self._db.discovery_jobs.find_one(
                    {"project_id": self._project_id}, {"_id": 0, "areas": 1}
                )
                areas = (doc or {}).get("areas") or []
                changed = False
                for a in areas:
                    if a.get("status") == "pending":
                        a["status"] = "stopped"
                        changed = True
                if changed:
                    update["areas"] = areas
            except Exception:
                # Progress writes must never break the parent job's
                # error propagation.
                pass
        await self._safe_upsert(update)

    # ----- caller-facing -----

    async def advance(self, phase_id: str, message: Optional[str] = None) -> None:
        """Move to a named phase. The phase id should match one in the
        constructor's `phases` list; out-of-band ids are still accepted
        (we just record the message + leave the index unchanged)."""
        idx = self._phase_ids.index(phase_id) if phase_id in self._phase_ids else None
        upd: Dict[str, Any] = {
            "phase": phase_id,
            "updated_at": _now(),
        }
        if idx is not None:
            upd["phase_index"] = idx
        if message:
            upd["message"] = message[:200]
        elif idx is not None:
            upd["message"] = self._phases[idx][1]
        await self._safe_upsert(upd)

    async def message(self, msg: str) -> None:
        """Update only the message line — keeps the current phase."""
        await self._safe_upsert(
            {"message": msg[:200], "updated_at": _now()}
        )

    async def append_narration(self, line: str) -> None:
        """Append a single line of plain-English narration to the
        running 'AI thinking' transcript. The frontend renders these
        as a vertical scroll of thoughts so the user sees the engine's
        reasoning across phases — not just a phase label."""
        if not line:
            return
        try:
            doc = await self._db.discovery_jobs.find_one(
                {"project_id": self._project_id}, {"_id": 0, "narration": 1}
            )
            current = (doc or {}).get("narration") or []
            current.append({
                "at": _now(),
                "text": str(line)[:400],
            })
            # Cap at 30 lines so the doc doesn't grow unbounded over a
            # long-running generation.
            current = current[-30:]
            await self._safe_upsert(
                {"narration": current, "updated_at": _now()}
            )
        except Exception:
            pass

    async def add_journey(self, entry: Dict[str, Any]) -> None:
        """Record a (cluster_prefix, journey_label, score) triple as it's
        identified. The frontend renders these as journey-coloured chips
        the moment they appear — that's the "semantic identification"
        feedback users get to see during a long crawl."""
        keep = {
            "prefix": str(entry.get("prefix") or "")[:80],
            "journey": str(entry.get("journey") or "")[:40],
            "score": float(entry.get("score") or 0.0),
            "module_name": str(entry.get("module_name") or "")[:80],
        }
        self._journeys.append(keep)
        await self._safe_upsert(
            {"journeys": self._journeys, "updated_at": _now()}
        )

    async def increment(self, counter: str, by: int = 1) -> None:
        """Bump a named counter (modules_added / cases_added). Persisted
        on every change so the UI can show 'cases generated: 7 → 12'."""
        self._counters[counter] = self._counters.get(counter, 0) + by
        await self._safe_upsert(
            {counter: self._counters[counter], "updated_at": _now()}
        )

    # --- structured intelligence updates ---
    # These power the 'show the AI thinking' panel in the frontend. Each
    # one sets a single field on the progress doc that the polling UI
    # picks up and renders.

    async def set_inventory(self, inventory: Dict[str, Any]) -> None:
        """Page inventory from Playwright/BeautifulSoup — counts of
        forms, buttons, links, etc. Lets the UI show the AI's 'view of
        the page' before any LLM call has run."""
        await self._safe_upsert({"inventory": inventory, "updated_at": _now()})

    async def set_surfaces(self, surfaces: List[Dict[str, Any]]) -> None:
        """Multi-surface journey inventory — one entry per page the
        crawler visited (entry / signup / signin / dashboard / …).
        UI renders these as a small list 'Walked N surfaces' with a
        chip per role so the user can see the engine actually went
        past the front door."""
        # Trim down to the fields the UI cares about — full snapshots
        # are big and not needed client-side.
        slim = [
            {
                "role": s.get("role"),
                "url": s.get("url"),
                "title": s.get("title", "")[:120],
                "highlights": (s.get("highlights") or [])[:6],
                "forms": s.get("forms", 0),
                "inputs": s.get("inputs", 0),
                "buttons": s.get("buttons", 0),
                "links": s.get("links", 0),
                "form_signatures": (s.get("form_signatures") or [])[:6],
                "accessible_from": s.get("accessible_from"),
            }
            for s in (surfaces or [])
        ][:10]
        await self._safe_upsert({"surfaces": slim, "updated_at": _now()})

    async def set_understanding(self, text: str) -> None:
        """Streaming buffer for the page-understanding sentence. Called
        from the LLM stream callback on every token; we throttle the
        Mongo writes to keep the load reasonable while still feeling
        live."""
        await self._safe_upsert(
            {"understanding": text[:2000], "updated_at": _now()}
        )

    async def set_areas(self, areas: List[Dict[str, Any]]) -> None:
        """Test-area cards as identified by the area-identification
        pass. Each entry: {name, rationale, status: 'pending' | 'done'}.
        UI renders these as cards; cases populate underneath as each
        area's per-area LLM call returns."""
        await self._safe_upsert(
            {"areas": areas, "updated_at": _now()}
        )

    async def set_surface_screenshots(self, surfaces: List[Dict[str, Any]]) -> None:
        """Persist per-surface thumbnail data so the frontend can render
        a visual strip of visited pages. Each entry: {role, url, screenshot_b64}."""
        items = []
        for s in (surfaces or [])[:10]:
            b64 = (s.get("screenshot_b64") or "")
            if not b64:
                continue
            items.append({
                "role": s.get("role") or "",
                "url": s.get("url") or "",
                "screenshot_b64": b64,
            })
        if items:
            await self._safe_upsert(
                {"surface_screenshots": items, "updated_at": _now()}
            )

    async def set_area_progress_message(
        self,
        area_name: str,
        message: str,
    ) -> None:
        """Set a per-area sub-status line (e.g. 'Drafting case 2 of 4').
        Renders inside the area card so users can see a living
        progress indicator instead of an opaque spinner."""
        try:
            await self._db.discovery_jobs.update_one(
                {
                    "project_id": self._project_id,
                    "areas": {"$elemMatch": {"name": area_name}},
                },
                {"$set": {
                    "areas.$.progress_message": (message or "")[:120],
                    "updated_at": _now(),
                }},
            )
        except Exception:
            pass

    async def set_area_status(
        self,
        area_name: str,
        status: str,
        error: Optional[str] = None,
    ) -> None:
        """Update one area's status using an atomic Mongo positional
        update. The earlier read-modify-write version raced when two
        per-area tasks finished close together — the second write would
        clobber the first's status flip and the UI ended up with a
        forever 'pending' spinner.

        On `failed`, also records the exception text so the UI can show
        what went wrong instead of just stopping the spinner."""
        try:
            update_fields: Dict[str, Any] = {
                "areas.$.status": status,
                "updated_at": _now(),
            }
            if error and status in ("failed", "stopped"):
                update_fields["areas.$.error"] = error[:240]
            await self._db.discovery_jobs.update_one(
                {
                    "project_id": self._project_id,
                    "areas": {"$elemMatch": {"name": area_name}},
                },
                {"$set": update_fields},
            )
        except Exception:
            pass

    async def set_cases_for_area(
        self, area_name: str, cases: List[Dict[str, Any]]
    ) -> None:
        """Push the cases just generated for one area into the
        cases_by_area map. Atomic Mongo dot-notation update so two
        concurrent per-area tasks don't overwrite each other's results.

        Mongo accepts spaces in dot-notation field segments; '.' and
        '$' do not. We sanitise the area name to be safe — the
        frontend looks the cases up by the same sanitised key, which
        we also persist on the area entry as `name_key` so the join
        works without leaking the sanitisation logic to the UI."""
        try:
            key = self._sanitise_area_key(area_name)
            payload = [
                {
                    "name": str(c.get("name") or "")[:120],
                    "priority": c.get("priority") or "medium",
                    "tags": (c.get("tags") or [])[:6],
                }
                for c in (cases or [])
            ][:30]
            await self._db.discovery_jobs.update_one(
                {"project_id": self._project_id},
                {"$set": {
                    f"cases_by_area.{key}": payload,
                    "updated_at": _now(),
                }},
                upsert=True,
            )
            # Also stamp the sanitised key on the matching area entry
            # so the frontend can look up cases without reimplementing
            # the sanitisation rule.
            await self._db.discovery_jobs.update_one(
                {
                    "project_id": self._project_id,
                    "areas": {"$elemMatch": {"name": area_name}},
                },
                {"$set": {"areas.$.name_key": key}},
            )
        except Exception:
            pass

    async def set_signup_status(self, result: dict) -> None:
        status = result.get("status") or "not_attempted"
        payload = {
            "signup_status": status,
            "updated_at": _now(),
        }
        if "reason" in result:
            payload["signup_reason"] = str(result["reason"])[:400]
        if "suggestion" in result:
            payload["signup_suggestion"] = str(result["suggestion"])[:400]
        if "via" in result:
            payload["signup_via"] = str(result["via"])[:40]
        await self._safe_upsert(payload)


    @staticmethod
    def _sanitise_area_key(name: str) -> str:
        """Map an area name to a Mongo-safe dotted-field segment.
        Reduces to [A-Za-z0-9_]+ — readable in the doc, safe with
        Mongo's update operators, deterministic so the frontend can
        derive the same key without server help (it doesn't need to;
        we stamp `name_key` on the area entry)."""
        import re as _re
        s = _re.sub(r"[^A-Za-z0-9]+", "_", name or "").strip("_")
        return s[:60] or "area"

    # ----- internals -----

    async def _safe_upsert(
        self, fields: Dict[str, Any], *, replace: bool = False
    ) -> None:
        try:
            if replace:
                await self._db.discovery_jobs.replace_one(
                    {"project_id": self._project_id},
                    {"project_id": self._project_id, **fields},
                    upsert=True,
                )
            else:
                await self._db.discovery_jobs.update_one(
                    {"project_id": self._project_id},
                    {"$set": fields},
                    upsert=True,
                )
        except Exception:
            # Progress writes must never break the parent job.
            pass


@asynccontextmanager
async def progress(
    db,
    project_id: str,
    kind: str = "discover",
    phases: Optional[Sequence[Tuple[str, str]]] = None,
):
    """Async context manager that begins / ends a progress job. Use this
    from any AI-bearing endpoint. On exception the tracker records the
    error reason; on clean exit it stamps `done`.

        async with progress(db, project_id, kind="discover") as track:
            await track.advance("fetching_snapshot")
            ...
    """
    selected = list(phases) if phases else list(PHASES.get(kind, PHASES["discover"]))
    track = ProgressTracker(db, project_id, kind, selected)
    await track._start()
    try:
        yield track
    except Exception as e:
        await track._finish(error=str(e))
        raise
    else:
        await track._finish()


async def get_status(db, project_id: str) -> Dict[str, Any]:
    """Read the latest progress doc for a project. Returns an idle stub
    if no job has ever been recorded — keeps the frontend from having to
    null-check."""
    doc = await db.discovery_jobs.find_one(
        {"project_id": project_id}, {"_id": 0}
    )
    if not doc:
        return {
            "project_id": project_id,
            "phase": "idle",
            "kind": None,
            "message": "",
            "phase_index": 0,
            "phase_total": 0,
            "phases": [],
            "journeys": [],
            "modules_added": 0,
            "cases_added": 0,
            "started_at": None,
            "updated_at": None,
            "finished_at": None,
            "error": None,
        }
    return doc


__all__ = ["progress", "get_status", "ProgressTracker", "PHASES"]
