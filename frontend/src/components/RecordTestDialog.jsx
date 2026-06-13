import React, { useEffect, useState } from "react";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "./ui/dialog";
import { Button } from "./ui/button";
import { Video, Check, Download, ArrowRight, ExternalLink } from "lucide-react";

/**
 * RecordTestDialog — Phase F-2 in-app CTA.
 *
 * Detection: listens for `window.postMessage({source:"greenlight-extension"})`
 * pings emitted by the extension's content script. If we hear one within
 * 1500 ms of opening the modal, render the "detected" panel; otherwise
 * render the "install" panel.
 */
export default function RecordTestDialog({ open, onOpenChange }) {
  const [extDetected, setExtDetected] = useState(false);
  const [extVersion, setExtVersion] = useState("");

  useEffect(() => {
    if (!open) return undefined;
    setExtDetected(false);
    setExtVersion("");
    let done = false;
    const onMessage = (e) => {
      if (done) return;
      const d = e && e.data;
      if (!d || typeof d !== "object") return;
      if (d.source === "greenlight-extension" && d.installed) {
        done = true;
        setExtDetected(true);
        setExtVersion(d.v || "");
      }
    };
    window.addEventListener("message", onMessage);
    // Ask the extension to ping us (handles late-mount on this page).
    try {
      window.postMessage({ source: "greenlight-app", kind: "ping_extension" }, "*");
    } catch (e) {
      /* ignore */
    }
    const timer = setTimeout(() => { done = true; }, 1500);
    return () => {
      window.removeEventListener("message", onMessage);
      clearTimeout(timer);
    };
  }, [open]);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-[520px]">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Video className="w-5 h-5 text-emerald-600" />
            Record a new test
          </DialogTitle>
          <DialogDescription>
            Click through your app and Greenlight turns the session into a
            runnable Playwright case.
          </DialogDescription>
        </DialogHeader>

        {extDetected ? (
          <DetectedPanel version={extVersion} onClose={() => onOpenChange(false)} />
        ) : (
          <InstallPanel />
        )}
      </DialogContent>
    </Dialog>
  );
}

function InstallPanel() {
  return (
    <div className="space-y-4 text-sm text-slate-700" data-testid="record-install-panel">
      <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-amber-900 text-[13px]">
        Greenlight Recorder isn&apos;t installed in this browser yet.
      </div>

      <ol className="space-y-3">
        <li className="flex gap-3">
          <span className="flex-shrink-0 w-6 h-6 rounded-full bg-emerald-600 text-white text-[12px] font-semibold flex items-center justify-center">
            1
          </span>
          <div>
            <div className="font-medium text-slate-900">Install the extension</div>
            <div className="text-[13px] text-slate-600">
              Web Store listing pending review. For now, load the unpacked
              extension from <code className="px-1 py-0.5 bg-slate-100 rounded">/app/extension/</code>{" "}
              — see <a href="/extension-auth" className="text-emerald-700 hover:underline">/extension-auth</a> for the
              full step-by-step.
            </div>
          </div>
        </li>
        <li className="flex gap-3">
          <span className="flex-shrink-0 w-6 h-6 rounded-full bg-emerald-600 text-white text-[12px] font-semibold flex items-center justify-center">
            2
          </span>
          <div>
            <div className="font-medium text-slate-900">Issue a token &amp; sign in</div>
            <div className="text-[13px] text-slate-600">
              Greenlight issues a 24-hour JWT for the extension popup. Paste
              it once and you&apos;re signed in.
            </div>
          </div>
        </li>
        <li className="flex gap-3">
          <span className="flex-shrink-0 w-6 h-6 rounded-full bg-emerald-600 text-white text-[12px] font-semibold flex items-center justify-center">
            3
          </span>
          <div>
            <div className="font-medium text-slate-900">Record &amp; save</div>
            <div className="text-[13px] text-slate-600">
              Pick this project, click <strong>Start recording</strong>, drive
              your app, then <strong>Stop &amp; save as case</strong>. The new
              case lands in this plan automatically.
            </div>
          </div>
        </li>
      </ol>

      <DialogFooter className="gap-2">
        <Button asChild variant="outline">
          <a
            href="https://chrome.google.com/webstore/category/extensions"
            target="_blank"
            rel="noreferrer"
          >
            <Download className="w-4 h-4 mr-1" /> Chrome Web Store
            <ExternalLink className="w-3 h-3 ml-1" />
          </a>
        </Button>
        <Button asChild className="bg-emerald-600 hover:bg-emerald-700">
          <a href="/extension-auth">
            Open setup guide <ArrowRight className="w-4 h-4 ml-1" />
          </a>
        </Button>
      </DialogFooter>
    </div>
  );
}

function DetectedPanel({ version, onClose }) {
  return (
    <div className="space-y-4 text-sm text-slate-700" data-testid="record-detected-panel">
      <div className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-emerald-900 text-[13px] flex items-center gap-2">
        <Check className="w-4 h-4" />
        Greenlight Recorder is installed{version ? ` (v${version})` : ""}.
      </div>

      <ol className="space-y-3">
        <li className="flex gap-3">
          <span className="flex-shrink-0 w-6 h-6 rounded-full bg-emerald-600 text-white text-[12px] font-semibold flex items-center justify-center">
            1
          </span>
          <div>
            <div className="font-medium text-slate-900">Open the extension popup</div>
            <div className="text-[13px] text-slate-600">
              Click the Greenlight Recorder icon in your toolbar. If you
              haven&apos;t signed in yet, paste your Greenlight URL + 24-hour
              token from <a href="/extension-auth" className="text-emerald-700 hover:underline">/extension-auth</a>.
            </div>
          </div>
        </li>
        <li className="flex gap-3">
          <span className="flex-shrink-0 w-6 h-6 rounded-full bg-emerald-600 text-white text-[12px] font-semibold flex items-center justify-center">
            2
          </span>
          <div>
            <div className="font-medium text-slate-900">Pick this project &amp; start recording</div>
            <div className="text-[13px] text-slate-600">
              Use the project picker in the popup. Click <strong>Start recording</strong>,
              drive your app, right-click any element to add an assertion.
            </div>
          </div>
        </li>
        <li className="flex gap-3">
          <span className="flex-shrink-0 w-6 h-6 rounded-full bg-emerald-600 text-white text-[12px] font-semibold flex items-center justify-center">
            3
          </span>
          <div>
            <div className="font-medium text-slate-900">Stop &amp; save</div>
            <div className="text-[13px] text-slate-600">
              The case appears in this plan automatically. Greenlight cleans
              up the name and description with AI when finalised.
            </div>
          </div>
        </li>
      </ol>

      <DialogFooter>
        <Button onClick={onClose} className="bg-emerald-600 hover:bg-emerald-700">
          Continue here
        </Button>
      </DialogFooter>
    </div>
  );
}
