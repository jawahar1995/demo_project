import React, { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "./ui/button";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";
import {
  Eye,
  MousePointer2,
  Pause,
  Play,
  X,
  Maximize2,
  Minimize2,
} from "lucide-react";
import { api, BACKEND_URL } from "../lib/api";

/* Live browser view.
   - Watching: passive JPEG frames from /ws/screenshots (pushed per case).
   - In control: /ws/control streams ~3 fps frames AND forwards the
     viewer's mouse/keyboard onto the live Playwright page — for captcha,
     OTP, or any step only a human can do. Editor role required; works on
     any OS (no VNC needed). */

function wsBase() {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const host = BACKEND_URL
    ? BACKEND_URL.replace(/^https?:/, "").replace(/\/$/, "")
    : `//${window.location.host}`;
  return `${proto}${host}`;
}

async function mintStreamToken(executionId) {
  const r = await api.post(`/executions/${executionId}/stream-token`);
  return r?.data?.token || "";
}

const TERMINAL_STATUSES = new Set(["passed", "failed", "stopped", "aborted"]);

export default function LiveBrowserViewer({
  executionId,
  vncPort, // legacy prop — kept for callers; no longer gates take-control
  open,
  onClose,
  executionStatus = null, // v1.9.0 — stop reconnect loops once the run ends
}) {
  const isFinished = TERMINAL_STATUSES.has(executionStatus);
  const [mode, setMode] = useState("watching"); // watching | controlling
  const [paused, setPaused] = useState(false);
  const [frame, setFrame] = useState(null);
  const [frameDims, setFrameDims] = useState(null); // {w,h} from control stream
  const [label, setLabel] = useState("");
  const [expanded, setExpanded] = useState(false);
  const [streamStatus, setStreamStatus] = useState("connecting");
  const [streamMessage, setStreamMessage] = useState("Connecting to live browser stream...");
  const watchWsRef = useRef(null);
  const controlWsRef = useRef(null);
  const frameRef = useRef(null);
  const lastMoveRef = useRef(0);
  const modeRef = useRef(mode);
  modeRef.current = mode;

  // Screenshot streaming WebSocket (scoped stream token)
  useEffect(() => {
    if (!open || !executionId) return;
    // v1.9.0 — a finished run will never publish another frame; the old
    // behaviour reconnected forever and showed "Waiting for execution…".
    if (isFinished) {
      setStreamStatus("ended");
      setStreamMessage(
        "Execution finished — live view has ended. Open the timeline for step screenshots.",
      );
      return;
    }
    let cancelled = false;
    // Audit B4: reconnect timers were fire-and-forget — unmounting while a
    // retry was pending opened a brand-new WS that the effect cleanup could
    // never reach (the server then held a phantom screenshot-stream
    // consumer). Track the pending timer + re-check `cancelled` at entry
    // and after the async token mint.
    let retryTimer = null;
    const scheduleReconnect = (delay = 2000) => {
      if (cancelled || retryTimer) return;
      setStreamStatus("reconnecting");
      setStreamMessage("Live stream disconnected. Reconnecting...");
      retryTimer = setTimeout(() => {
        retryTimer = null;
        connect();
      }, delay);
    };

    const connect = async () => {
      if (cancelled) return;
      setStreamStatus("connecting");
      setStreamMessage("Connecting to live browser stream...");
      let streamToken = "";
      try {
        streamToken = await mintStreamToken(executionId);
      } catch {
        scheduleReconnect(3000);
        return;
      }
      if (cancelled) return; // unmounted during the token round-trip
      const qs = streamToken ? `?token=${encodeURIComponent(streamToken)}` : "";
      const ws = new WebSocket(`${wsBase()}/ws/screenshots/${executionId}${qs}`);
      watchWsRef.current = ws;
      ws.onopen = () => {
        setStreamStatus("connected");
        setStreamMessage("Connected. Waiting for the runner to publish a browser frame...");
      };
      ws.onmessage = (e) => {
        if (cancelled || modeRef.current === "controlling") return;
        try {
          const msg = JSON.parse(e.data);
          if (msg.type === "frame") {
            setFrame(msg.data);
            setLabel(msg.label || "");
            setStreamStatus("streaming");
            setStreamMessage(msg.label ? `Showing ${msg.label}` : "Live browser stream active");
          } else if (msg.type === "status" || msg.type === "ping") {
            setStreamStatus(msg.type === "ping" ? "waiting" : "connected");
            setStreamMessage(msg.message || "Connected. Waiting for the next browser frame...");
          }
        } catch {}
      };
      ws.onclose = () => {
        if (watchWsRef.current === ws) watchWsRef.current = null;
        scheduleReconnect(2000);
      };
      ws.onerror = () => {
        setStreamStatus("error");
        setStreamMessage("Live stream connection failed.");
        scheduleReconnect(3000);
      };
    };
    connect();

    return () => {
      cancelled = true;
      if (retryTimer) {
        clearTimeout(retryTimer);
        retryTimer = null;
      }
      if (watchWsRef.current) {
        watchWsRef.current.close();
        watchWsRef.current = null;
      }
    };
  }, [open, executionId, isFinished]);

  const closeControlWs = useCallback(() => {
    if (controlWsRef.current) {
      try { controlWsRef.current.close(); } catch {}
      controlWsRef.current = null;
    }
  }, []);

  // Clean up control session on unmount/close.
  useEffect(() => {
    if (!open) closeControlWs();
    return closeControlWs;
  }, [open, closeControlWs]);

  const handlePause = async () => {
    try {
      await api.executionControl(executionId, "pause");
      setPaused(true);
      toast.success("Execution paused");
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Failed to pause");
    }
  };

  const handleResume = async () => {
    try {
      await api.executionControl(executionId, "resume");
      setPaused(false);
      toast.success("Execution resumed");
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Failed to resume");
    }
  };

  const handleTakeControl = async () => {
    let streamToken = "";
    try {
      streamToken = await mintStreamToken(executionId);
    } catch (e) {
      toast.error("Couldn't authorize the control session");
      return;
    }
    const qs = streamToken ? `?token=${encodeURIComponent(streamToken)}` : "";
    const ws = new WebSocket(`${wsBase()}/ws/control/${executionId}${qs}`);
    controlWsRef.current = ws;
    ws.onopen = () => {
      setMode("controlling");
      toast.success("You're in control — click and type directly in the browser");
    };
    ws.onmessage = (e) => {
      try {
        const msg = JSON.parse(e.data);
        if (msg.type === "frame") {
          setFrame(msg.data);
          setFrameDims({ w: msg.w, h: msg.h });
          setLabel("live control");
          setStreamStatus("streaming");
          setStreamMessage("Live control stream active");
        } else if (msg.type === "error") {
          toast.error(msg.message || "Control session ended");
          handleReleaseControl();
        }
      } catch {}
    };
    ws.onclose = () => {
      if (modeRef.current === "controlling") {
        setMode("watching");
        setFrameDims(null);
      }
      controlWsRef.current = null;
    };
    ws.onerror = () => {
      toast.error("Control connection failed — is the run still in flight?");
    };
  };

  const handleReleaseControl = () => {
    closeControlWs();
    setMode("watching");
    setFrameDims(null);
    toast.success("Released control — watch-only mode");
  };

  // ---- input forwarding (only while controlling) ----------------------

  const sendEvent = useCallback((ev) => {
    const ws = controlWsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      try { ws.send(JSON.stringify(ev)); } catch {}
    }
  }, []);

  /* Map a pointer event to 0..1 coordinates on the REAL page, accounting
     for object-contain letterboxing of the <img>. */
  const normalise = useCallback((e) => {
    const img = frameRef.current;
    if (!img) return null;
    const rect = img.getBoundingClientRect();
    const natW = frameDims?.w || img.naturalWidth || rect.width;
    const natH = frameDims?.h || img.naturalHeight || rect.height;
    if (!natW || !natH || !rect.width || !rect.height) return null;
    const scale = Math.min(rect.width / natW, rect.height / natH);
    const drawnW = natW * scale;
    const drawnH = natH * scale;
    const offX = rect.left + (rect.width - drawnW) / 2;
    const offY = rect.top + (rect.height - drawnH) / 2;
    const x = (e.clientX - offX) / drawnW;
    const y = (e.clientY - offY) / drawnH;
    if (x < 0 || x > 1 || y < 0 || y > 1) return null;
    return { x, y };
  }, [frameDims]);

  const onMouseMove = useCallback((e) => {
    if (modeRef.current !== "controlling") return;
    const now = Date.now();
    if (now - lastMoveRef.current < 40) return; // ~25 ev/s cap
    lastMoveRef.current = now;
    const pt = normalise(e);
    if (pt) sendEvent({ t: "move", ...pt });
  }, [normalise, sendEvent]);

  const onMouseDown = useCallback((e) => {
    if (modeRef.current !== "controlling") return;
    e.preventDefault();
    const pt = normalise(e);
    const button = e.button === 2 ? "right" : e.button === 1 ? "middle" : "left";
    if (pt) sendEvent({ t: "down", ...pt, button });
  }, [normalise, sendEvent]);

  const onMouseUp = useCallback((e) => {
    if (modeRef.current !== "controlling") return;
    e.preventDefault();
    const pt = normalise(e);
    const button = e.button === 2 ? "right" : e.button === 1 ? "middle" : "left";
    if (pt) sendEvent({ t: "up", ...pt, button });
  }, [normalise, sendEvent]);

  const onWheel = useCallback((e) => {
    if (modeRef.current !== "controlling") return;
    e.preventDefault();
    const pt = normalise(e);
    if (pt) sendEvent({ t: "wheel", ...pt, dy: e.deltaY });
  }, [normalise, sendEvent]);

  // Keyboard capture while controlling.
  useEffect(() => {
    if (mode !== "controlling") return undefined;
    const down = (e) => {
      // Leave browser-level shortcuts (devtools, tab switch) alone.
      if (e.metaKey || (e.ctrlKey && !["c", "v", "x", "a"].includes(e.key.toLowerCase()))) return;
      e.preventDefault();
      sendEvent({ t: "keydown", key: e.key });
    };
    const up = (e) => {
      if (e.metaKey) return;
      sendEvent({ t: "keyup", key: e.key });
    };
    window.addEventListener("keydown", down, true);
    window.addEventListener("keyup", up, true);
    return () => {
      window.removeEventListener("keydown", down, true);
      window.removeEventListener("keyup", up, true);
    };
  }, [mode, sendEvent]);

  if (!open) return null;
  const statusTone = streamStatus === "streaming"
    ? "bg-emerald-100 text-emerald-700 border-emerald-200 dark:bg-emerald-900/40 dark:text-emerald-300 dark:border-emerald-700"
    : streamStatus === "error"
      ? "bg-red-100 text-red-700 border-red-200 dark:bg-red-900/40 dark:text-red-300 dark:border-red-700"
      : streamStatus === "ended"
        ? "bg-gray-100 text-gray-600 border-gray-200 dark:bg-gray-800 dark:text-gray-300 dark:border-gray-700"
        : "bg-amber-100 text-amber-700 border-amber-200 dark:bg-amber-900/40 dark:text-amber-300 dark:border-amber-700";

  return (
    <div
      className={`fixed bg-white dark:bg-gray-900 border border-gray-300 dark:border-gray-600 shadow-2xl z-50 transition-all flex flex-col overflow-hidden ${
        expanded ? "inset-3 sm:inset-6" : "bottom-4 right-4 w-[min(92vw,720px)] max-h-[72vh]"
      }`}
      style={{ borderRadius: 8 }}
      data-testid="live-browser-viewer"
    >
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border-b border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-800/80">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <span className="text-[10px] uppercase tracking-wider font-mono text-gray-500 dark:text-gray-400">
            Live Browser
          </span>
          <span
            className={`text-[9px] font-mono px-1.5 py-0.5 rounded-full border ${
              mode === "controlling"
                ? "bg-amber-100 text-amber-700 border-amber-300"
                : "bg-blue-50 text-blue-700 border-blue-200"
            }`}
          >
            {mode === "controlling" ? (
              <MousePointer2 size={10} className="inline mr-1" />
            ) : (
              <Eye size={10} className="inline mr-1" />
            )}
            {mode === "controlling" ? "In Control" : "Watching"}
          </span>
          {label && (
            <span className="max-w-[180px] truncate text-[9px] text-gray-400">
              {label}
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center justify-end gap-1">
          {!isFinished && (paused ? (
            <Button
              size="sm"
              variant="outline"
              className="h-6 px-2 text-[10px]"
              onClick={handleResume}
              data-testid="live-resume-btn"
            >
              <Play size={10} className="mr-1" /> Resume
            </Button>
          ) : (
            <Button
              size="sm"
              variant="outline"
              className="h-6 px-2 text-[10px]"
              onClick={handlePause}
              data-testid="live-pause-btn"
            >
              <Pause size={10} className="mr-1" /> Pause
            </Button>
          ))}
          {!isFinished && (mode === "controlling" ? (
            <Button
              size="sm"
              variant="outline"
              className="h-6 px-2 text-[10px] border-amber-300 text-amber-700"
              onClick={handleReleaseControl}
              data-testid="live-release-control-btn"
            >
              Release
            </Button>
          ) : (
            <Button
              size="sm"
              variant="outline"
              className="h-6 px-2 text-[10px]"
              onClick={handleTakeControl}
              data-testid="live-take-control-btn"
            >
              Take Control
            </Button>
          ))}
          <Button
            size="sm"
            variant="ghost"
            className="h-6 w-6 p-0"
            onClick={() => setExpanded(!expanded)}
            title={expanded ? "Restore live view" : "Expand live view"}
          >
            {expanded ? <Minimize2 size={10} /> : <Maximize2 size={10} />}
          </Button>
          <Button
            size="sm"
            variant="ghost"
            className="h-6 w-6 p-0"
            onClick={onClose}
            data-testid="live-close-btn"
            title="Close live view"
          >
            <X size={12} />
          </Button>
        </div>
      </div>

      <div className="flex items-center gap-2 border-b border-gray-200 px-3 py-1.5 text-[11px] dark:border-gray-700">
        <span className={`rounded-full border px-2 py-0.5 font-mono uppercase ${statusTone}`}>
          {streamStatus}
        </span>
        <span className="min-w-0 flex-1 truncate text-gray-600 dark:text-gray-300">{streamMessage}</span>
      </div>

      {/* Browser view */}
      <div
        className={`min-h-0 bg-gray-100 dark:bg-gray-950 flex items-center justify-center overflow-hidden ${
          mode === "controlling" ? "ring-2 ring-amber-400 ring-inset" : ""
        }`}
        style={{ height: expanded ? "auto" : "min(50vh, 360px)", flex: expanded ? "1 1 0%" : "0 0 auto" }}
        onContextMenu={(e) => mode === "controlling" && e.preventDefault()}
      >
        {frame ? (
          <img
            ref={frameRef}
            src={`data:image/jpeg;base64,${frame}`}
            alt={label || "Browser screenshot"}
            draggable={false}
            className={`h-full w-full object-contain ${
              mode === "controlling" ? "cursor-crosshair select-none" : ""
            }`}
            onMouseMove={onMouseMove}
            onMouseDown={onMouseDown}
            onMouseUp={onMouseUp}
            onWheel={onWheel}
          />
        ) : (
          <div className="text-gray-400 text-xs text-center max-w-[80%]">
            {streamStatus !== "ended" && streamStatus !== "error" && (
              <Loader size={16} className="mx-auto mb-2 animate-spin" />
            )}
            {streamMessage || "Waiting for execution..."}
          </div>
        )}
      </div>
    </div>
  );
}

function Loader({ size, className }) {
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
    >
      <circle cx="12" cy="12" r="10" stroke="#E5E7EB" strokeWidth="3" />
      <path
        strokeWidth="3"
        strokeLinecap="round"
      />
    </svg>
  );
}
