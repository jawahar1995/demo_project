/**
 * Phase B (v1.40) — Live execution event stream hook.
 *
 * Subscribes to `GET /api/executions/:id/events` (SSE) and exposes:
 *   - events: chronological array (replay window + live events).
 *   - status: 'connecting' | 'live' | 'replay' | 'reconnecting' | 'error'.
 *   - lastSeq: highest seq seen (used for resume on reconnect).
 *
 * Reconnect strategy: exponential backoff, 250 ms → 4 s, capped.
 * `?after_seq=<lastSeq>` is appended on reconnect so we don't re-process
 * the replay window.
 *
 * EventSource cannot send Authorization headers. We mint a short-lived
 * scoped token via POST /stream-token (cookie-authenticated) and pass
 * it as ?token= on the SSE URL.
 */
import { useEffect, useRef, useState } from "react";
import { api, BACKEND_URL } from "../lib/api";

const BACKEND = BACKEND_URL || "";

const RECONNECT_MIN_MS = 250;
const RECONNECT_MAX_MS = 4000;

/**
 * @param {string|null} executionId
 * @param {{ paused?: boolean }} opts
 */
export function useExecutionStream(executionId, opts = {}) {
  const { paused = false } = opts;
  const [events, setEvents] = useState([]);
  const [status, setStatus] = useState("connecting");
  const [lastSeq, setLastSeq] = useState(0);
  const lastSeqRef = useRef(0);
  const esRef = useRef(null);
  const retryRef = useRef(RECONNECT_MIN_MS);
  const stoppedRef = useRef(false);

  useEffect(() => {
    if (!executionId || paused) {
      setStatus("idle");
      return undefined;
    }
    stoppedRef.current = false;
    lastSeqRef.current = 0;
    retryRef.current = RECONNECT_MIN_MS;

    const connect = async () => {
      if (stoppedRef.current) return;
      setStatus(lastSeqRef.current > 0 ? "reconnecting" : "connecting");

      let streamToken = "";
      try {
        const tokRes = await api.post(
          `/executions/${encodeURIComponent(executionId)}/stream-token`,
        );
        streamToken = tokRes?.data?.token || "";
      } catch (_e) {
        setStatus("error");
        return;
      }

      const params = new URLSearchParams();
      if (streamToken) params.set("token", streamToken);
      if (lastSeqRef.current > 0) params.set("after_seq", String(lastSeqRef.current));
      const qs = params.toString();
      const url = `${BACKEND}/api/executions/${encodeURIComponent(executionId)}/events${
        qs ? `?${qs}` : ""
      }`;

      let es;
      try {
        es = new EventSource(url);
      } catch (e) {
        setStatus("error");
        return;
      }
      esRef.current = es;

      es.onopen = () => {
        retryRef.current = RECONNECT_MIN_MS;
        setStatus("live");
      };

      const handleEvent = (e) => {
        let parsed;
        try {
          parsed = JSON.parse(e.data);
        } catch (_err) {
          return;
        }
        // replay_complete is a synthetic flag for finished runs — flip
        // pill to "Replay" so the UI knows there's nothing live coming.
        if (parsed.type === "replay_complete") {
          setStatus("replay");
          return;
        }
        // Update last seq (monotonic, server-assigned).
        if (typeof parsed.seq === "number" && parsed.seq > lastSeqRef.current) {
          lastSeqRef.current = parsed.seq;
          setLastSeq(parsed.seq);
        }
        setEvents((prev) => {
          // De-dupe by seq (replay window can overlap on reconnect).
          if (prev.length && prev[prev.length - 1].seq === parsed.seq) return prev;
          return [...prev, parsed];
        });
        // execution_finished → server closes the stream after a brief
        // grace; flip pill to "Replay" once we receive it.
        if (parsed.type === "execution_finished") {
          setStatus("replay");
        }
      };

      // Catch-all for the generic message channel.
      es.onmessage = handleEvent;
      // Also listen on each typed event channel — EventSource will
      // dispatch to typed listeners when the server sends `event: foo`.
      [
        "execution_started",
        "execution_progress",
        "case_started",
        "step_started",
        "step_finished",
        "case_finished",
        "heal_attempt",
        "narration",
        "execution_finished",
        "replay_complete",
      ].forEach((t) => es.addEventListener(t, handleEvent));

      es.onerror = () => {
        try {
          es.close();
        } catch (_e) {
          /* noop */
        }
        if (stoppedRef.current) return;
        setStatus("reconnecting");
        const backoff = retryRef.current;
        retryRef.current = Math.min(retryRef.current * 2, RECONNECT_MAX_MS);
        setTimeout(connect, backoff);
      };
    };

    connect();
    return () => {
      stoppedRef.current = true;
      try {
        if (esRef.current) esRef.current.close();
      } catch (_err) {
        /* noop */
      }
    };
  }, [executionId, paused]);

  return { events, status, lastSeq };
}

export default useExecutionStream;
