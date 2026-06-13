import React, { useEffect, useState } from "react";
import { api } from "../lib/api";
import { Button } from "../components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "../components/ui/card";
import { Copy, Check, KeyRound, RefreshCw, ExternalLink } from "lucide-react";
import { toast } from "sonner";

export default function ExtensionAuth() {
  const [token, setToken] = useState("");
  const [expiresAt, setExpiresAt] = useState("");
  const [issuing, setIssuing] = useState(false);
  const [copied, setCopied] = useState(false);
  const publicGreenlightUrl =
    typeof window !== "undefined" && window.location?.origin
      ? window.location.origin
      : "https://greenlightyourapp.com";

  const issue = async () => {
    setIssuing(true);
    try {
      const out = await api.request("post", "/auth/issue-extension-token");
      setToken(out.extension_token || "");
      setExpiresAt(out.expires_at || "");
      toast.success("Extension token issued — valid for 24 hours");
    } catch (e) {
      toast.error("Could not issue token: " + (e.message || ""));
    } finally {
      setIssuing(false);
    }
  };

  // Auto-issue on first load
  useEffect(() => {
    issue();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const copyToken = async () => {
    if (!token) return;
    try {
      await navigator.clipboard.writeText(token);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
      toast.success("Token copied to clipboard");
    } catch (e) {
      toast.error("Clipboard write failed — copy the textarea contents manually");
    }
  };

  const copyBackendUrl = async () => {
    try {
      await navigator.clipboard.writeText(publicGreenlightUrl);
      toast.success("Greenlight URL copied");
    } catch (e) {
      // ignore
    }
  };

  return (
    <div className="max-w-3xl mx-auto py-8 px-6 space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900 flex items-center gap-2">
          <KeyRound className="w-6 h-6 text-emerald-600" />
          Greenlight Recorder — Extension Token
        </h1>
        <p className="text-sm text-slate-600 mt-1">
          Issue a 24-hour JWT for the Chrome extension, then paste it into
          the popup along with your Greenlight URL.
        </p>
      </div>

      <Card className="border-emerald-100 shadow-sm">
        <CardHeader>
          <CardTitle className="text-base">Step 1 — Greenlight URL</CardTitle>
          <CardDescription>
            The extension popup uses this public URL and calls its /api routes,
            so it follows whichever backend this deployment is configured to use.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex items-stretch gap-2">
            <input
              readOnly
              value={publicGreenlightUrl}
              className="flex-1 px-3 py-2 text-sm font-mono border border-slate-200 rounded-md bg-slate-50 text-slate-900"
              data-testid="ext-backend-url"
            />
            <Button onClick={copyBackendUrl} variant="outline" size="sm">
              <Copy className="w-4 h-4 mr-1" /> Copy
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card className="border-emerald-100 shadow-sm">
        <CardHeader>
          <CardTitle className="text-base">
            Step 2 — Extension token (24h)
          </CardTitle>
          <CardDescription>
            Paste this into the popup's <span className="font-mono">Extension token</span>{" "}
            field. After 24 hours, return here and click{" "}
            <span className="font-mono">Issue new token</span>.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <textarea
            readOnly
            value={token}
            rows={5}
            className="w-full px-3 py-2 text-xs font-mono border border-slate-200 rounded-md bg-slate-50 text-slate-900 break-all"
            data-testid="ext-token"
          />
          {expiresAt ? (
            <div className="text-xs text-slate-500">
              Expires:{" "}
              <span className="font-mono text-slate-700">
                {new Date(expiresAt).toLocaleString()}
              </span>
            </div>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <Button
              onClick={copyToken}
              disabled={!token}
              className="bg-emerald-600 hover:bg-emerald-700"
              data-testid="copy-ext-token"
            >
              {copied ? (
                <Check className="w-4 h-4 mr-1" />
              ) : (
                <Copy className="w-4 h-4 mr-1" />
              )}
              {copied ? "Copied!" : "Copy token"}
            </Button>
            <Button
              onClick={issue}
              variant="outline"
              disabled={issuing}
              data-testid="reissue-ext-token"
            >
              <RefreshCw
                className={
                  "w-4 h-4 mr-1 " + (issuing ? "animate-spin" : "")
                }
              />
              {issuing ? "Issuing…" : "Issue new token"}
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Step 3 — Install the extension</CardTitle>
          <CardDescription>
            Load the unpacked extension once, then sign in inside the popup.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-2 text-sm text-slate-700">
          <ol className="list-decimal pl-5 space-y-1">
            <li>
              Open <code className="px-1 py-0.5 bg-slate-100 rounded">chrome://extensions/</code>.
            </li>
            <li>Toggle <strong>Developer mode</strong> on (top-right).</li>
            <li>
              Click <strong>Load unpacked</strong> and pick the{" "}
              <code className="px-1 py-0.5 bg-slate-100 rounded">/app/extension</code>{" "}
              directory.
            </li>
            <li>
              Click the Greenlight Recorder toolbar icon, paste the values
              above, and click <strong>Sign in</strong>.
            </li>
            <li>
              Pick a project, click <strong>Start recording</strong>, drive
              your app, then <strong>Stop &amp; save</strong>.
            </li>
          </ol>
          <p className="pt-3 text-xs text-slate-500">
            See the extension's{" "}
            <code className="px-1 py-0.5 bg-slate-100 rounded">README.md</code>{" "}
            for full reference.
            <a
              href="https://developer.chrome.com/docs/extensions/mv3/getstarted/"
              target="_blank"
              rel="noreferrer"
              className="text-emerald-700 hover:underline ml-2 inline-flex items-center gap-1"
            >
              MV3 docs
              <ExternalLink className="w-3 h-3" />
            </a>
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
