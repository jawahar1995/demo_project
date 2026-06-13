// Greenlight Recorder — content script.
// Captures user interactions, derives semantic selectors, masks
// passwords client-side BEFORE shipping over the wire.

(function () {
  if (window.__GL_RECORDER_INSTALLED__) return;
  window.__GL_RECORDER_INSTALLED__ = true;

  const INPUT_DEBOUNCE_MS = 800;
  const PASSWORD_PLACEHOLDER = "<masked>";

  let activeRecording = false;
  let recordingId = null;
  let lastUrl = location.href;
  let extensionContextAlive = true;

  function runtimeAvailable() {
    return (
      extensionContextAlive &&
      typeof chrome !== "undefined" &&
      chrome.runtime &&
      chrome.runtime.id
    );
  }

  function markContextInvalidated(e) {
    const msg = String((e && e.message) || e || "");
    if (msg.includes("Extension context invalidated")) {
      extensionContextAlive = false;
      activeRecording = false;
      recordingId = null;
      return true;
    }
    return false;
  }

  function sendRuntimeMessage(msg, cb) {
    if (!runtimeAvailable()) return false;
    try {
      chrome.runtime.sendMessage(msg, (resp) => {
        const err = chrome.runtime && chrome.runtime.lastError;
        if (err && markContextInvalidated(err)) return;
        if (cb) cb(resp);
      });
      return true;
    } catch (e) {
      markContextInvalidated(e);
      return false;
    }
  }

  function isRecorderUI(el) {
    // Defensive — ignore events that originated inside a hypothetical
    // recorder iframe / popup. The popup runs in its own document
    // anyway so this is mostly belt-and-braces.
    return false;
  }

  function safeText(s) {
    if (s === null || s === undefined) return "";
    return String(s).replace(/\s+/g, " ").trim();
  }

  function getRole(el) {
    if (!el || !el.tagName) return null;
    const explicit = el.getAttribute && el.getAttribute("role");
    if (explicit) return explicit;
    const tag = el.tagName.toLowerCase();
    if (tag === "button") return "button";
    if (tag === "a" && el.getAttribute("href")) return "link";
    if (tag === "input") {
      const t = (el.getAttribute("type") || "text").toLowerCase();
      if (["button", "submit", "reset"].includes(t)) return "button";
      if (t === "checkbox") return "checkbox";
      if (t === "radio") return "radio";
      return "textbox";
    }
    if (tag === "select") return "combobox";
    if (tag === "textarea") return "textbox";
    return null;
  }

  function accessibleName(el) {
    if (!el) return "";
    const aria = safeText(el.getAttribute && el.getAttribute("aria-label"));
    if (aria) return aria;
    const labelledBy = el.getAttribute && el.getAttribute("aria-labelledby");
    if (labelledBy) {
      const ref = document.getElementById(labelledBy);
      if (ref) return safeText(ref.textContent || "");
    }
    if (el.id) {
      const lab = document.querySelector(`label[for='${CSS.escape(el.id)}']`);
      if (lab) return safeText(lab.textContent || "");
    }
    // Wrapping <label>
    const wrapping = el.closest && el.closest("label");
    if (wrapping) return safeText(wrapping.textContent || "");
    // Buttons: visible text
    const tag = (el.tagName || "").toLowerCase();
    if (["button", "a", "summary"].includes(tag)) return safeText(el.textContent || "").slice(0, 80);
    if (tag === "input") {
      const v = el.getAttribute("value");
      if (v) return safeText(v);
      const ph = el.getAttribute("placeholder");
      if (ph) return safeText(ph);
    }
    return "";
  }

  function getTestId(el) {
    if (!el || !el.getAttribute) return "";
    return (
      el.getAttribute("data-testid") ||
      el.getAttribute("data-test") ||
      el.getAttribute("data-cy") ||
      el.getAttribute("data-qa") ||
      ""
    );
  }

  function cssPath(el) {
    if (!(el instanceof Element)) return "";
    const parts = [];
    let cur = el;
    while (cur && cur.nodeType === 1 && parts.length < 6) {
      let part = cur.tagName.toLowerCase();
      if (cur.id) {
        part += `#${CSS.escape(cur.id)}`;
        parts.unshift(part);
        break;
      }
      const cls = (cur.className || "").toString().trim().split(/\s+/).filter(Boolean).slice(0, 2);
      if (cls.length) part += "." + cls.map((c) => CSS.escape(c)).join(".");
      // nth-of-type for stability
      const parent = cur.parentElement;
      if (parent) {
        const same = Array.from(parent.children).filter((c) => c.tagName === cur.tagName);
        if (same.length > 1) {
          const idx = same.indexOf(cur) + 1;
          part += `:nth-of-type(${idx})`;
        }
      }
      parts.unshift(part);
      cur = cur.parentElement;
    }
    return parts.join(" > ");
  }

  function deriveSelectors(el) {
    const role = getRole(el);
    const name = accessibleName(el);
    const test_id = getTestId(el);
    const tag = (el && el.tagName) ? el.tagName.toLowerCase() : "";
    let text = "";
    if (["button", "a", "summary"].includes(tag)) {
      text = safeText(el.textContent || "").slice(0, 80);
    }
    return {
      role: role ? { role: role, name: name || "" } : null,
      aria_label: el && el.getAttribute ? safeText(el.getAttribute("aria-label") || "") : "",
      test_id: test_id || "",
      text: text,
      css: cssPath(el),
    };
  }

  function postEvent(ev) {
    try {
      sendRuntimeMessage({ kind: "capture_event", event: ev });
    } catch (e) {
      // SW may be sleeping; first send wakes it.
    }
  }

  // ---- Event handlers ----------------------------------------------

  function isPasswordInput(el) {
    if (!el || !el.getAttribute) return false;
    if (el.tagName && el.tagName.toLowerCase() === "input" && (el.type || "").toLowerCase() === "password") return true;
    // Heuristic: name / id / autocomplete look password-y.
    const hay = [
      el.getAttribute("name") || "",
      el.id || "",
      el.getAttribute("autocomplete") || "",
    ].join(" ").toLowerCase();
    return /password|passwd|\bpwd\b|secret/.test(hay);
  }

  function inputDescriptor(el) {
    return {
      tag: (el && el.tagName) ? el.tagName.toLowerCase() : "",
      input_type: (el && el.type) ? String(el.type).toLowerCase() : "",
    };
  }

  // Debounce inputs per-element so a 10-key word becomes one event.
  const debouncedInputs = new WeakMap();
  function onInput(e) {
    if (!activeRecording) return;
    const el = e.target;
    if (!el) return;
    if (isRecorderUI(el)) return;
    const masked = isPasswordInput(el);

    let timer = debouncedInputs.get(el);
    if (timer) { clearTimeout(timer); }
    timer = setTimeout(() => {
      debouncedInputs.delete(el);
      const desc = inputDescriptor(el);
      const event = {
        type: "input",
        ts: Date.now() / 1000,
        url: location.href,
        selectors: deriveSelectors(el),
        value: masked ? PASSWORD_PLACEHOLDER : (el.value || ""),
        masked: masked,
        tag: desc.tag,
        input_type: desc.input_type,
      };
      postEvent(event);
    }, INPUT_DEBOUNCE_MS);
    debouncedInputs.set(el, timer);
  }

  function onChange(e) {
    if (!activeRecording) return;
    const el = e.target;
    if (!el) return;
    const tag = (el.tagName || "").toLowerCase();
    if (tag === "select") {
      postEvent({
        type: "change",
        ts: Date.now() / 1000,
        url: location.href,
        selectors: deriveSelectors(el),
        value: el.value || "",
        tag: "select",
      });
    } else if (tag === "input" && ["checkbox", "radio"].includes((el.type || "").toLowerCase())) {
      postEvent({
        type: "click",
        ts: Date.now() / 1000,
        url: location.href,
        selectors: deriveSelectors(el),
        tag: tag,
      });
    }
  }

  function onClick(e) {
    if (!activeRecording) return;
    const el = e.target;
    if (!el) return;
    if (isRecorderUI(el)) return;
    // Ignore plain text-node clicks — capture the closest interactive
    // ancestor when available so role/name resolution is meaningful.
    let target = el;
    if (target && target.closest) {
      const interactive = target.closest("button, a, [role], input, select, textarea, summary");
      if (interactive) target = interactive;
    }
    postEvent({
      type: "click",
      ts: Date.now() / 1000,
      url: location.href,
      selectors: deriveSelectors(target),
      tag: (target.tagName || "").toLowerCase(),
    });
  }

  function onSubmit(e) {
    if (!activeRecording) return;
    const el = e.target;
    postEvent({
      type: "submit",
      ts: Date.now() / 1000,
      url: location.href,
      selectors: deriveSelectors(el),
      tag: "form",
    });
  }

  function onNavigate() {
    if (!activeRecording) return;
    const cur = location.href;
    if (cur === lastUrl) return;
    lastUrl = cur;
    postEvent({
      type: "navigate",
      ts: Date.now() / 1000,
      url: cur,
    });
  }

  // SPA navigation hook
  (function () {
    const orig = history.pushState;
    history.pushState = function () {
      const r = orig.apply(this, arguments);
      setTimeout(onNavigate, 0);
      return r;
    };
    const orig2 = history.replaceState;
    history.replaceState = function () {
      const r = orig2.apply(this, arguments);
      setTimeout(onNavigate, 0);
      return r;
    };
    window.addEventListener("popstate", onNavigate);
    window.addEventListener("hashchange", onNavigate);
  })();

  // Initial navigate event on script load
  function emitInitialNavigate() {
    if (!activeRecording) return;
    postEvent({ type: "navigate", ts: Date.now() / 1000, url: location.href });
    lastUrl = location.href;
  }

  // ---- Context menu assertions -------------------------------------

  let lastContextEl = null;
  document.addEventListener("contextmenu", (e) => {
    lastContextEl = e.target;
  }, true);

  if (runtimeAvailable()) {
    try {
      chrome.runtime.onMessage.addListener((msg) => {
        if (!msg || !msg.kind) return;
        if (msg.kind === "context_assert" && activeRecording) {
          const id = msg.menuItemId;
          if (id === "gl_assert_text") {
            const expected = window.prompt("Assert this element's text contains:", safeText((lastContextEl && lastContextEl.textContent) || "").slice(0, 80));
            if (!expected) return;
            postEvent({
              type: "assert_text",
              ts: Date.now() / 1000,
              url: location.href,
              selectors: deriveSelectors(lastContextEl),
              expected: expected,
              op: "contains",
            });
          } else if (id === "gl_assert_visible") {
            postEvent({
              type: "assert_visible",
              ts: Date.now() / 1000,
              url: location.href,
              selectors: deriveSelectors(lastContextEl),
            });
          } else if (id === "gl_assert_url") {
            const expected = window.prompt("Assert URL contains:", location.pathname || "/");
            if (!expected) return;
            postEvent({
              type: "assert_url",
              ts: Date.now() / 1000,
              url: location.href,
              expected: expected,
              op: "contains",
            });
          }
        }
      });
    } catch (e) {
      markContextInvalidated(e);
    }
  }

  // ---- In-app detection ping ----------------------------------------
  // Lets the Greenlight web app know the extension is installed by
  // posting a message that the page can listen for. We post once
  // immediately and then on any URL change so SPAs see it too.
  function pingHostPage() {
    try {
      const manifestVersion =
        runtimeAvailable() && chrome.runtime.getManifest
          ? chrome.runtime.getManifest().version
          : "0.1.0";
      window.postMessage(
        {
          source: "greenlight-extension",
          v: manifestVersion,
          installed: true,
          recording: activeRecording,
        },
        "*",
      );
    } catch (e) {
      markContextInvalidated(e);
    }
  }
  pingHostPage();
  // Re-ping when the host page asks (so a late mount on this page can still
  // detect us).
  window.addEventListener("message", (e) => {
    if (!e || !e.data) return;
    if (e.data.source === "greenlight-app" && e.data.kind === "ping_extension") {
      pingHostPage();
    }
  });

  // ---- Wire up listeners --------------------------------------------
  document.addEventListener("click", onClick, true);
  document.addEventListener("input", onInput, true);
  document.addEventListener("change", onChange, true);
  document.addEventListener("submit", onSubmit, true);

  // ---- Sync with background SW --------------------------------------
  sendRuntimeMessage({ kind: "is_recording" }, (resp) => {
    if (resp && resp.is_recording) {
      activeRecording = true;
      recordingId = resp.recording_id;
      emitInitialNavigate();
    }
  });

  // Refresh state every few seconds so toggling start/stop in the
  // popup eventually reaches every open tab.
  const syncTimer = setInterval(() => {
    if (!runtimeAvailable()) {
      clearInterval(syncTimer);
      return;
    }
    sendRuntimeMessage({ kind: "is_recording" }, (resp) => {
      if (!resp) return;
      const wasActive = activeRecording;
      activeRecording = !!resp.is_recording;
      recordingId = resp.recording_id || null;
      if (!wasActive && activeRecording) {
        emitInitialNavigate();
      }
    });
  }, 2000);
})();
