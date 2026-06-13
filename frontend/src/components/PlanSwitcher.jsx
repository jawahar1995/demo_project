import React, { useState } from "react";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "./ui/select";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "./ui/dialog";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import { Button } from "./ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
  DropdownMenuSeparator,
} from "./ui/dropdown-menu";
import { api } from "../lib/api";
import { formatApiErrorDetail } from "../lib/utils";
import { toast } from "sonner";
import {
  Plus,
  Copy,
  Trash2,
  Edit3,
  ChevronDown,
  Check,
  Sparkles,
  Layers,
} from "lucide-react";

export const PlanSwitcher = ({ projectId, plans, currentPlanId, onChange }) => {
  const [createOpen, setCreateOpen] = useState(false);
  const [renameOpen, setRenameOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [aiGen, setAiGen] = useState(true);

  const currentPlan = plans.find((p) => p.id === currentPlanId) || plans[0];

  const switchPlan = (planId) => {
    onChange(planId);
  };

  const setActive = async (planId) => {
    await api.activatePlan(planId);
    toast.success("Plan set as active");
    onChange(planId, { reload: true });
  };

  const cloneCurrent = async () => {
    if (!currentPlan) return;
    const newName = window.prompt("Name for cloned plan:", `${currentPlan.name} copy`);
    if (!newName) return;
    setBusy(true);
    try {
      const cloned = await api.clonePlan(currentPlan.id, { name: newName });
      toast.success("Plan cloned");
      onChange(cloned.id, { reload: true });
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Clone failed");
    } finally {
      setBusy(false);
    }
  };

  const removeCurrent = async () => {
    if (!currentPlan) return;
    if (!window.confirm(`Delete plan "${currentPlan.name}"? This cannot be undone.`)) return;
    setBusy(true);
    try {
      await api.deletePlan(currentPlan.id);
      toast.success("Plan deleted");
      onChange(null, { reload: true });
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Delete failed");
    } finally {
      setBusy(false);
    }
  };

  const renameCurrent = async () => {
    setBusy(true);
    try {
      await api.renamePlan(currentPlan.id, { name, description });
      toast.success("Plan renamed");
      setRenameOpen(false);
      onChange(currentPlan.id, { reload: true });
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Rename failed");
    } finally {
      setBusy(false);
    }
  };

  const create = async () => {
    setBusy(true);
    try {
      const p = await api.createPlan(projectId, {
        name,
        description,
        ai_generate: aiGen,
      });
      toast.success(aiGen ? "Plan created with AI" : "Plan created");
      setCreateOpen(false);
      setName("");
      setDescription("");
      onChange(p.id, { reload: true });
    } catch (e) {
      toast.error(formatApiErrorDetail(e.response?.data?.detail) || "Create failed");
    } finally {
      setBusy(false);
    }
  };

  if (!plans?.length) return null;

  return (
    <div className="flex items-center gap-2" data-testid="plan-switcher">
      <Layers size={14} className="text-gray-500 dark:text-gray-400" />
      <Select value={currentPlanId} onValueChange={switchPlan}>
        <SelectTrigger className="h-9 min-w-[200px]" data-testid="plan-select">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {plans.map((p) => (
            <SelectItem key={p.id} value={p.id}>
              <div className="flex items-center gap-2">
                <span>{p.name}</span>
                {p.is_active && (
                  <Check size={11} className="text-emerald-600" />
                )}
                <span className="text-[10px] font-mono text-gray-400">
                  ({p.case_count})
                </span>
              </div>
            </SelectItem>
          ))}
        </SelectContent>
      </Select>

      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            size="sm"
            variant="outline"
            className="h-9"
            aria-label="Open plan actions"
            data-testid="plan-menu-btn"
          >
            <ChevronDown size={14} />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem
            onClick={() => {
              setName("");
              setDescription("");
              setAiGen(true);
              setCreateOpen(true);
            }}
            data-testid="plan-new-item"
          >
            <Plus size={14} className="mr-2" /> New plan
          </DropdownMenuItem>
          <DropdownMenuItem onClick={cloneCurrent} disabled={busy}>
            <Copy size={14} className="mr-2" /> Clone current
          </DropdownMenuItem>
          <DropdownMenuItem
            onClick={() => {
              setName(currentPlan?.name || "");
              setDescription(currentPlan?.description || "");
              setRenameOpen(true);
            }}
          >
            <Edit3 size={14} className="mr-2" /> Rename
          </DropdownMenuItem>
          {currentPlan && !currentPlan.is_active && (
            <DropdownMenuItem onClick={() => setActive(currentPlan.id)}>
              <Check size={14} className="mr-2" /> Set as active
            </DropdownMenuItem>
          )}
          <DropdownMenuSeparator />
          <DropdownMenuItem
            onClick={removeCurrent}
            disabled={busy || plans.length <= 1}
            className="text-red-600"
          >
            <Trash2 size={14} className="mr-2" /> Delete
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      {currentPlan?.is_active && (
        <span className="text-[10px] font-mono uppercase tracking-wider text-emerald-600 bg-blue-50 border border-blue-200 px-1.5 py-0.5">
          active
        </span>
      )}

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="font-heading">New plan</DialogTitle>
          </DialogHeader>
          <Label>Name</Label>
          <Input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Smoke, Regression - Auth, Post-deploy"
            data-testid="new-plan-name"
          />
          <Label>Description</Label>
          <Input
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
          <label className="flex items-center gap-2 text-sm mt-2">
            <input
              type="checkbox"
              checked={aiGen}
              onChange={(e) => setAiGen(e.target.checked)}
            />
            <Sparkles size={12} className="text-emerald-600" />
            Auto-generate test cases with AI
          </label>
          <DialogFooter>
            <Button variant="outline" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={create}
              disabled={!name || busy}
              className="bg-emerald-600 hover:bg-emerald-700"
              data-testid="new-plan-create-btn"
            >
              {busy ? "Creating..." : "Create"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={renameOpen} onOpenChange={setRenameOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="font-heading">Rename plan</DialogTitle>
          </DialogHeader>
          <Label>Name</Label>
          <Input value={name} onChange={(e) => setName(e.target.value)} />
          <Label>Description</Label>
          <Input
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
          <DialogFooter>
            <Button variant="outline" onClick={() => setRenameOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={renameCurrent}
              disabled={!name || busy}
              className="bg-emerald-600 hover:bg-emerald-700"
            >
              {busy ? "Saving..." : "Save"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
};
