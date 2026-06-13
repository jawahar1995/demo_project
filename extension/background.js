// Greenlight Recorder — MV3 service worker.
//
// Owns the recording state. Forwards events from content.js to the
// configured Greenlight backend, batching every ~1.5 s so we don't
// hammer the API on every keystroke. Also creates context menu items
// for `assert_text` / `assert_visible` / `assert_url` since DOM
// selection happens in the page context.

const BATCH_MS = 1500;
const BATCH_MAX = 50;

// State (kept in chrome.storage.local so it survives SW restarts).
async function getCfg() {
  const o = await chrome.storage.local.get([
    "api_base",
    "token",
    "project_id",
    "plan_id",
    "recording_id",
    "is_recording",
    "event_count",
    "started_at",
    "last_event_preview",
  ]);
  return o;
}
async function setCfg(patch) {
  await chrome.storage.local.set(patch);
}

function normalizeApiBase(base) {
  return String(base || "")
    .trim()
    .replace(/\/+$/, "")
    .replace(/\/api$/i, "");
}

// Pending events buffer (in-memory; flushed periodically).
const pending = [];
let flushTimer = null;

async function postJson(path, body) {
  const cfg = await getCfg();
  const url = normalizeApiBase(cfg.api_base) + path;
  const r = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${cfg.token || ""}`,
    },
    body: JSON.stringify(body || {}),
  });
  if (!r.ok) {
    let detail = "";
    try { detail = (await r.json()).detail || ""; } catch (e) { /* ignore */ }
    throw new Error(`HTTP ${r.status} ${detail}`);
  }
  return r.json();
}

async function getJson(path) {
  const cfg = await getCfg();
  const url = normalizeApiBase(cfg.api_base) + path;
  const r = await fetch(url, {
    headers: { Authorization: `Bearer ${cfg.token || ""}` },
  });
  if (!r.ok) {
    let detail = "";
    try { detail = (await r.json()).detail || ""; } catch (e) { /* ignore */ }
    throw new Error(`HTTP ${r.status} ${detail}`);
  }
  return r.json();
}

async function flushPending() {
  flushTimer = null;
  const cfg = await getCfg();
  if (!cfg.is_recording || !cfg.recording_id) return;
  if (pending.length === 0) return;
  const batch = pending.splice(0, pending.length);
  try {
    const out = await postJson(
      `/api/extension/recordings/${cfg.recording_id}/events`,
      { events: batch },
    );
    await setCfg({
      event_count: out.total_events || 0,
      last_event_preview: summariseEvent(batch[batch.length - 1]),
    });
  } catch (e) {
    // Re-queue on failure (cap at 200 so a sustained outage can't
    // grow the buffer indefinitely).
    pending.unshift(...batch.slice(-200));
    console.warn("Greenlight Recorder — flush failed:", e.message);
  }
}

function scheduleFlush() {
  if (pending.length >= BATCH_MAX) {
    if (flushTimer) { clearTimeout(flushTimer); flushTimer = null; }
    flushPending();
    return;
  }
  if (!flushTimer) flushTimer = setTimeout(flushPending, BATCH_MS);
}

function summariseEvent(ev) {
  if (!ev) return "";
  if (ev.type === "navigate") return `nav → ${ev.url || "?"}`;
  if (ev.type === "click") {
    const sel = ev.selectors || {};
    const name = (sel.role && sel.role.name) || sel.aria_label || sel.text || sel.test_id || sel.css || "?";
    return `click ${String(name).slice(0, 40)}`;
  }
  if (ev.type === "input") {
    return `fill ${ev.masked ? "<masked>" : (ev.value || "").slice(0, 30)}`;
  }
  if (ev.type === "change") return `select ${(ev.value || "").slice(0, 30)}`;
  if (ev.type === "submit") return "submit";
  if (ev.type && ev.type.startsWith("assert_")) return `${ev.type} ${ev.expected || ""}`.trim();
  return ev.type || "event";
}

// -------------------------------- Messages from content.js / popup.js

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  (async () => {
    if (msg && msg.kind === "is_recording") {
      const cfg = await getCfg();
      sendResponse({
        is_recording: !!cfg.is_recording,
        recording_id: cfg.recording_id || null,
      });
      return;
    }
    if (msg && msg.kind === "capture_event") {
      const cfg = await getCfg();
      if (!cfg.is_recording) { sendResponse({ ok: false, reason: "not_recording" }); return; }
      pending.push(msg.event);
      scheduleFlush();
      sendResponse({ ok: true, queued: pending.length });
      return;
    }
    if (msg && msg.kind === "start_recording") {
      try {
        const out = await postJson("/api/extension/recordings", {
          project_id: msg.project_id,
          plan_id: msg.plan_id || null,
          name: msg.name || null,
          start_url: msg.start_url || "",
        });
        await setCfg({
          is_recording: true,
          recording_id: out.recording_id,
          project_id: out.project_id,
          plan_id: out.plan_id,
          event_count: 0,
          started_at: Date.now(),
          last_event_preview: "",
        });
        sendResponse({ ok: true, recording_id: out.recording_id, plan_id: out.plan_id });
      } catch (e) {
        sendResponse({ ok: false, error: e.message });
      }
      return;
    }
    if (msg && msg.kind === "stop_recording") {
      try {
        await flushPending();
        const cfg = await getCfg();
        if (!cfg.recording_id) { sendResponse({ ok: false, error: "No active recording" }); return; }
        const out = await postJson(
          `/api/extension/recordings/${cfg.recording_id}/finalize`,
          { case_name: msg.case_name || null },
        );
        await setCfg({
          is_recording: false,
          recording_id: null,
          last_finalized: out,
        });
        sendResponse({ ok: true, ...out });
      } catch (e) {
        sendResponse({ ok: false, error: e.message });
      }
      return;
    }
    if (msg && msg.kind === "cancel_recording") {
      pending.length = 0;
      await setCfg({
        is_recording: false,
        recording_id: null,
        event_count: 0,
        last_event_preview: "",
      });
      sendResponse({ ok: true });
      return;
    }
    if (msg && msg.kind === "verify_token") {
      try {
        const me = await getJson("/api/auth/me");
        sendResponse({ ok: true, user: me });
      } catch (e) {
        sendResponse({ ok: false, error: e.message });
      }
      return;
    }
    if (msg && msg.kind === "list_projects") {
      try {
        const items = await getJson("/api/projects");
        sendResponse({ ok: true, projects: items });
      } catch (e) {
        sendResponse({ ok: false, error: e.message });
      }
      return;
    }
    if (msg && msg.kind === "list_plans") {
      try {
        const items = await getJson(`/api/projects/${msg.project_id}/plans`);
        sendResponse({ ok: true, plans: items });
      } catch (e) {
        sendResponse({ ok: false, error: e.message });
      }
      return;
    }
  })();
  return true; // keep channel open for async sendResponse
});

// -------------------------------- Context menus (assertions)

function registerContextMenus() {
  try { chrome.contextMenus.removeAll(); } catch (e) { /* ignore */ }
  chrome.contextMenus.create({
    id: "gl_assert_text",
    title: "Greenlight: Assert text contains…",
    contexts: ["all"],
  });
  chrome.contextMenus.create({
    id: "gl_assert_visible",
    title: "Greenlight: Assert element visible",
    contexts: ["all"],
  });
  chrome.contextMenus.create({
    id: "gl_assert_url",
    title: "Greenlight: Assert URL contains…",
    contexts: ["page", "frame"],
  });
}

chrome.runtime.onInstalled.addListener(registerContextMenus);
chrome.runtime.onStartup.addListener(registerContextMenus);
registerContextMenus();

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (!tab || !tab.id) return;
  chrome.tabs.sendMessage(
    tab.id,
    {
      kind: "context_assert",
      menuItemId: info.menuItemId,
      srcUrl: info.srcUrl,
      pageUrl: info.pageUrl,
    },
    () => {
      // The tab may not have a live content script anymore, especially right
      // after extension reload/update. Reading lastError prevents an unchecked
      // runtime error from surfacing in the extension console.
      void (chrome.runtime && chrome.runtime.lastError);
    },
  );
});
