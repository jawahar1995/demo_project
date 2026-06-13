import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "./ui/dialog";
import { Textarea } from "./ui/textarea";
import { Label } from "./ui/label";
import { Button } from "./ui/button";
import { api } from "../lib/api";
import { toast } from "sonner";
import { formatApiErrorDetail } from "../lib/utils";
import {
  Sparkles,
  Loader2,
  Wand2,
  Play,
  CheckCircle2,
  X,
  Save,
} from "lucide-react";

export const AIFixDialog = ({
  open,
  onOpenChange,
  projectId,
  caseRun,
  failedStep,
}) => {
  const navigate = useNavigate();
  const [instruction, setInstruction] = useState("");
  const [phase, setPhase] = useState("idle"); // idle | regenerating | preview | applying | rerunning
  const [proposed, setProposed] = useState(null);

  const close = () => {
    setInstruction("");
    setPhase("idle");
    setProposed(null);
    onOpenChange(false);
  };

  const failureContext = failedStep
    ? {
        failed_step_index: failedStep.index,
        execution_id: caseRun?.execution_id || null,
        case_run_id: caseRun?.id || null,
        screenshot: failedStep.screenshot || null,
        engine: caseRun?.engine || null,
        failed_action: failedStep.action,
        failed_params: failedStep.params,
        failed_selector: failedStep.selector,
        error_message: failedStep.error,
        page_url: failedStep.context?.url || caseRun?.page_url || null,
        page_title: failedStep.context?.title || null,
        visible_text: failedStep.context?.visible_text || null,
        console_logs: failedStep.context?.console || null,
        network_failures: failedStep.context?.network || null,
        tried_alternatives: failedStep.tried_alternatives || null,
      }
    : null;

  const regenerate = async () => {
    setPhase("regenerating");
    try {
      const result = await api.regenerateCase(
        projectId,
        caseRun.case_id,
        instruction,
        failureContext,
        true // dry_run
      );
      setProposed(result.proposed);
      setPhase("preview");
    } catch (e) {
      setPhase("idle");
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "AI rewrite failed");
    }
  };

  const apply = async () => {
    setPhase("applying");
    try {
      await api.applyCase(projectId, caseRun.case_id, proposed);
      toast.success("Changes applied");
      return true;
    } catch (e) {
      setPhase("preview");
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Apply failed");
      return false;
    }
  };

  const applyOnly = async () => {
    const ok = await apply();
    if (ok) close();
  };

  const applyAndRerun = async () => {
    const ok = await apply();
    if (!ok) return;
    setPhase("rerunning");
    try {
      const ex = await api.runSingleCase(projectId, caseRun.case_id);
      toast.success("Re-running this case...");
      navigate(`/projects/${projectId}/executions/${ex.id}`);
      close();
    } catch (e) {
      setPhase("preview");
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Failed to re-run");
    }
  };

  return (
    <Dialog open={open} onOpenChange={(v) => !v && close()}>
      <DialogContent className="max-w-xl" data-testid="ai-fix-dialog">
        <DialogHeader>
          <DialogTitle className="font-heading">
            <span className="inline-flex items-center gap-2">
              <Sparkles size={16} className="text-emerald-600" />
              {failedStep ? "Fix with AI" : "Improve with AI"}
            </span>
          </DialogTitle>
        </DialogHeader>

        {failedStep && (
          <div
            className="border border-red-200 bg-red-50 p-3 text-xs"
            data-testid="ai-fix-context"
          >
            <div className="font-mono text-[10px] uppercase tracking-wider text-red-700 mb-1">
              Failure context
            </div>
            <div className="font-medium text-red-900">
              Step {failedStep.index + 1} · {failedStep.action}
            </div>
            <div className="text-red-700 mt-0.5">{failedStep.description}</div>
            {failedStep.error && (
              <pre className="mt-2 font-mono text-[11px] text-red-800 whitespace-pre-wrap break-all">
                {failedStep.error}
              </pre>
            )}
          </div>
        )}

        {phase === "idle" && (
          <>
            <Label className="mt-2">
              {failedStep
                ? "Additional instruction (optional)"
                : "How should the case be improved?"}
            </Label>
            <Textarea
              rows={4}
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
              placeholder={
                failedStep
                  ? "e.g. the button moved into a dropdown — open the menu first; use a more specific selector"
                  : "e.g. this looks like a false-pass — the sign-up form actually requires org_name, country, password fields. Add fill steps and assert URL contains '/dashboard' after submit."
              }
              data-testid="ai-fix-instruction"
            />
            <DialogFooter>
              <Button variant="outline" onClick={close}>Cancel</Button>
              <Button
                onClick={regenerate}
                className="bg-emerald-600 hover:bg-emerald-700"
                data-testid="ai-fix-regenerate-btn"
              >
                <Wand2 size={14} className="mr-2" /> Generate proposal
              </Button>
            </DialogFooter>
          </>
        )}

        {phase === "regenerating" && (
          <div className="py-8 text-center text-sm text-gray-500 font-mono ai-pulse">
            <Loader2 size={20} className="mx-auto mb-2 animate-spin text-emerald-600" />
            AI is analyzing the failure and rewriting the test...
          </div>
        )}

        {phase === "preview" && proposed && (
          <>
            <div className="text-[10px] uppercase tracking-[0.25em] text-gray-500 dark:text-gray-400 mt-2">
              Proposed (not saved yet)
            </div>
            {/* Chunk C1 — Root-cause summary surfaced at the top of the
                Fix-with-AI preview. Hidden entirely when null/missing
                so there's no empty box. */}
            {proposed.root_cause && (
              <div
                className="mt-2 border border-amber-200 dark:border-amber-800 bg-amber-50 dark:bg-amber-900/20 p-3"
                data-testid="fix-with-ai-root-cause"
              >
                <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-[0.25em] text-amber-700 dark:text-amber-400 font-mono mb-1">
                  <Sparkles size={11} className="text-amber-600" aria-hidden="true" />
                  Root cause
                </div>
                <div className="text-xs text-amber-900 dark:text-amber-200">
                  {proposed.root_cause}
                </div>
              </div>
            )}
            <div className="border border-blue-200 bg-blue-50/40 p-3">
              <div className="flex items-center gap-2 text-blue-900 text-sm font-semibold">
                <Sparkles size={14} className="text-emerald-600" />
                {proposed.name}
              </div>
              {proposed.description && (
                <div className="text-xs text-blue-900/70 mt-1">
                  {proposed.description}
                </div>
              )}
              <ol className="mt-2 ml-2 space-y-1 list-decimal list-inside max-h-56 overflow-auto">
                {(proposed.steps || []).map((s, i) => (
                  <li
                    key={i}
                    className="text-xs font-mono text-blue-900"
                    data-testid={`proposed-step-${i}`}
                  >
                    <span className="text-blue-700">{s.action}</span>{" "}
                    {s.description ||
                      s.url ||
                      s.selector ||
                      s.text ||
                      ""}
                  </li>
                ))}
              </ol>
            </div>
            <DialogFooter className="flex-wrap gap-2">
              <Button
                variant="outline"
                onClick={close}
                data-testid="ai-fix-discard-btn"
              >
                <X size={14} className="mr-2" /> Discard
              </Button>
              <Button
                variant="outline"
                onClick={() => {
                  setProposed(null);
                  setPhase("idle");
                }}
                data-testid="ai-fix-retry-btn"
              >
                <Wand2 size={14} className="mr-2" /> Tweak & retry
              </Button>
              <Button
                variant="outline"
                onClick={applyOnly}
                data-testid="ai-fix-apply-btn"
              >
                <Save size={14} className="mr-2" /> Apply
              </Button>
              <Button
                onClick={applyAndRerun}
                className="bg-emerald-600 hover:bg-emerald-700"
                data-testid="ai-fix-apply-rerun-btn"
              >
                <Play size={14} className="mr-2" /> Apply &amp; re-run
              </Button>
            </DialogFooter>
          </>
        )}

        {phase === "applying" && (
          <div className="py-6 text-center text-sm text-gray-500 font-mono">
            <Loader2 size={18} className="mx-auto mb-2 animate-spin text-emerald-600" />
            Saving changes...
          </div>
        )}

        {phase === "rerunning" && (
          <div className="py-6 text-center text-sm text-gray-500 font-mono">
            <Loader2 size={18} className="mx-auto mb-2 animate-spin text-emerald-600" />
            Starting new execution...
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
};
