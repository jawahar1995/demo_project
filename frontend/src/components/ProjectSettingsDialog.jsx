import React from "react";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetDescription,
} from "./ui/sheet";
import { ProjectSettingsContent } from "./ProjectSettingsContent";

export const ProjectSettingsDialog = ({ open, onOpenChange, project, onSaved }) => (
  <Sheet open={open} onOpenChange={onOpenChange}>
    <SheetContent side="right" className="w-full sm:max-w-3xl overflow-hidden p-0 flex flex-col" data-testid="project-settings-dialog">
      <SheetHeader className="px-6 py-4 border-b border-gray-200 dark:border-gray-700 shrink-0">
        <SheetTitle className="font-heading text-lg">Project settings</SheetTitle>
        <SheetDescription className="sr-only">Configure project metadata, auth, environments, and integrations.</SheetDescription>
      </SheetHeader>
      <div className="flex-1 flex flex-col overflow-hidden">
        <ProjectSettingsContent project={project} onSaved={onSaved} onDismiss={() => onOpenChange(false)} variant="sheet" />
      </div>
    </SheetContent>
  </Sheet>
);
