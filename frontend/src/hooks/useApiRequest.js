/**
 * useApiRequest — Phase 7.3 generic request-state hook.
 *
 * Lifted from Phase 7.2's `useProjectsRequest` so the skeleton/error/
 * retry pattern can land on `/dashboard`, `/projects/:id`, and any
 * future surface without copy-pasting the state machine.
 *
 * Signature:
 *
 *   const { data, loading, error, isStale, retry, refetch } =
 *     useApiRequest(() => api.listProjects({ cursor }), {
 *       deps: [cursor],
 *       initialData: [],
 *       staleAfterMs: 30000,
 *     });
 *
 * Behaviour:
 *
 *   - `loading: true` until the first request settles.
 *   - On 4xx/5xx, `error: { status, message }`. The bearer token, if
 *     any, is scrubbed from the message before storing so it cannot
 *     leak into the UI or analytics.
 *   - `retry()` (alias `refetch()`) re-fires the fetcher.
 *   - `staleAfterMs`, if set, flips `isStale: true` after that many ms
 *     since the last successful response. No auto-refetch — caller
 *     decides what to do with the bool.
 */
import { useCallback, useContext, useEffect, useRef, useState } from "react";
import { OrgCtx } from "../lib/OrgContext";

function _normalizeError(err) {
  if (!err) return null;
  const status = err.status ?? err.response?.status ?? null;
  let message =
    err.response?.data?.detail ||
    err.response?.data?.message ||
    err.message ||
    String(err);
  // Scrub bearer tokens just in case a transport library echoed the
  // header into the message body.
  if (typeof message === "string") {
    message = message.replace(/Bearer\s+[A-Za-z0-9._-]+/g, "Bearer <redacted>");
  }
  return { status, message };
}

export default function useApiRequest(fetcher, opts = {}) {
  const { deps = [], initialData = null, staleAfterMs = null } = opts;
  // Phase 9.2 — every org-scoped data hook should refire when the
  // user switches active org. We pull the id from OrgContext directly
  // so callers don't have to thread it through every site.
  // When no OrgProvider is mounted (e.g. unit tests, public pages)
  // the context default returns `activeOrgId: null` and this becomes
  // a no-op.
  const { activeOrgId } = useContext(OrgCtx);
  const [state, setState] = useState({
    data: initialData,
    loading: true,
    error: null,
  });
  const [tick, setTick] = useState(0);
  const lastSuccessRef = useRef(0);
  const [isStale, setIsStale] = useState(false);

  // Re-fire whenever any dep changes OR retry() is called.
  // We deliberately include `deps` spread in the dep array so callers
  // can pass mutable values without dance-routing through useMemo.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => {
    let alive = true;
    setState((s) => ({ ...s, loading: true, error: null }));
    setIsStale(false);
    Promise.resolve()
      .then(fetcher)
      .then((data) => {
        if (!alive) return;
        lastSuccessRef.current = Date.now();
        setState({ data, loading: false, error: null });
      })
      .catch((err) => {
        if (!alive) return;
        setState({ data: initialData, loading: false, error: _normalizeError(err) });
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick, activeOrgId]);

  // Optional staleness tracker.
  useEffect(() => {
    if (!staleAfterMs || !lastSuccessRef.current) return undefined;
    const t = setTimeout(() => {
      setIsStale(true);
    }, staleAfterMs);
    return () => clearTimeout(t);
  }, [staleAfterMs, state.data]);

  const retry = useCallback(() => setTick((n) => n + 1), []);

  return {
    data: state.data,
    loading: state.loading,
    error: state.error,
    isStale,
    retry,
    refetch: retry,
  };
}
