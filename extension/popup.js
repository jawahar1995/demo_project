// Greenlight Recorder — popup logic.

const $ = (id) => document.getElementById(id);
const DEFAULT_GREENLIGHT_URL = "https://greenlightyourapp.com";

async function readCfg() {
  return chrome.storage.local.get([
    "api_base", "token", "project_id", "plan_id", "is_recording",
    "recording_id", "event_count", "last_event_preview", "last_finalized",
    "signed_in_as",
  ]);
}
async function writeCfg(p) { return chrome.storage.local.set(p); }

function showErr(msg) {
  const e = $("err");
  e.style.display = msg ? "block" : "none";
  e.textContent = msg || "";
}

function setView(name) {
  for (const id of ["signin", "signed_in", "recording_panel", "finalized"]) {
    $(id).style.display = id === name ? "block" : "none";
  }
}

function sendBg(msg) {
  return new Promise((resolve) => {
    try {
      chrome.runtime.sendMessage(msg, (resp) => {
        const err = chrome.runtime && chrome.runtime.lastError;
        if (err) {
          resolve({
            ok: false,
            error: err.message || "Extension context unavailable. Reload the tab and reopen the recorder.",
          });
          return;
        }
        resolve(resp || { ok: false, error: "no_response" });
      });
    } catch (e) {
      resolve({
        ok: false,
        error: e.message || "Extension context unavailable. Reload the tab and reopen the recorder.",
      });
    }
  });
}

async function refreshFromState() {
  const cfg = await readCfg();
  const publicUrl = cfg.api_base || DEFAULT_GREENLIGHT_URL;
  $("api_base").value = publicUrl;
  if (!cfg.token || !cfg.api_base || !cfg.signed_in_as) {
    setView("signin");
    if (cfg.token) $("token").value = cfg.token;
    return;
  }
  if (cfg.is_recording) {
    setView("recording_panel");
    $("event_count").textContent = cfg.event_count || 0;
    $("last_event").textContent = cfg.last_event_preview || "—";
    return;
  }
  if (cfg.last_finalized) {
    setView("finalized");
    const f = cfg.last_finalized;
    $("finalized_msg").innerHTML = `Saved <strong>${(f.case_name || "Recorded case")}</strong> with ${f.step_count} step${f.step_count === 1 ? "" : "s"} (id: <code>${f.case_id}</code>).`;
    return;
  }
  setView("signed_in");
  $("who").textContent = cfg.signed_in_as;
  await populateProjects(cfg);
}

async function populateProjects(cfg) {
  const resp = await sendBg({ kind: "list_projects" });
  if (!resp.ok) {
    showErr("Could not load projects: " + (resp.error || ""));
    return;
  }
  const sel = $("project");
  sel.innerHTML = "";
  for (const p of (resp.projects || [])) {
    const o = document.createElement("option");
    o.value = p.id;
    o.textContent = p.name + " — " + (p.url || "");
    sel.appendChild(o);
  }
  if (cfg.project_id) sel.value = cfg.project_id;
  await populatePlans();
  sel.addEventListener("change", () => populatePlans());
}

async function populatePlans() {
  const projId = $("project").value;
  if (!projId) return;
  const resp = await sendBg({ kind: "list_plans", project_id: projId });
  const sel = $("plan");
  sel.innerHTML = '<option value="">— use active plan —</option>';
  if (resp.ok) {
    for (const pl of (resp.plans || [])) {
      const o = document.createElement("option");
      o.value = pl.id;
      o.textContent = pl.name + (pl.is_active ? " (active)" : "");
      sel.appendChild(o);
    }
  }
}

// -------- handlers ----------------------------------------------------

$("sign_in").addEventListener("click", async () => {
  showErr("");
  const api = $("api_base").value.trim().replace(/\/+$/, "").replace(/\/api$/i, "");
  const tok = $("token").value.trim();
  if (!api || !tok) { showErr("Please paste both Greenlight URL and token."); return; }
  await writeCfg({ api_base: api, token: tok });
  const resp = await sendBg({ kind: "verify_token" });
  if (!resp.ok) {
    showErr("Token rejected: " + (resp.error || ""));
    return;
  }
  await writeCfg({ signed_in_as: resp.user.email || resp.user.id });
  await refreshFromState();
});

$("sign_out").addEventListener("click", async () => {
  await writeCfg({
    token: "", signed_in_as: "", is_recording: false,
    recording_id: null, last_finalized: null,
  });
  await refreshFromState();
});

$("start").addEventListener("click", async () => {
  showErr("");
  const projId = $("project").value;
  const planId = $("plan").value || null;
  const name = $("case_name").value.trim() || null;
  if (!projId) { showErr("Pick a project."); return; }
  await writeCfg({ last_finalized: null });
  const resp = await sendBg({
    kind: "start_recording", project_id: projId, plan_id: planId, name: name,
  });
  if (!resp.ok) { showErr("Could not start: " + (resp.error || "")); return; }
  await refreshFromState();
});

$("stop").addEventListener("click", async () => {
  showErr("");
  $("stop").disabled = true;
  const cfg = await readCfg();
  const name = $("case_name") ? $("case_name").value.trim() : "";
  const resp = await sendBg({ kind: "stop_recording", case_name: name || null });
  $("stop").disabled = false;
  if (!resp.ok) { showErr("Finalize failed: " + (resp.error || "")); return; }
  await refreshFromState();
});

$("cancel").addEventListener("click", async () => {
  await sendBg({ kind: "cancel_recording" });
  await refreshFromState();
});

$("new_recording").addEventListener("click", async () => {
  await writeCfg({ last_finalized: null });
  await refreshFromState();
});

// Live event-count refresh
setInterval(async () => {
  const cfg = await readCfg();
  if (cfg.is_recording) {
    $("event_count").textContent = cfg.event_count || 0;
    $("last_event").textContent = cfg.last_event_preview || "—";
  }
}, 1000);

refreshFromState();
