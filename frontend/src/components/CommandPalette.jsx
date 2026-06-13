import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
  CommandShortcut,
} from "./ui/command";
import {
  LayoutDashboard,
  FolderOpen,
  FolderPlus,
  Settings,
  CreditCard,
  LifeBuoy,
  GitBranch,
  BookOpen,
  Moon,
} from "lucide-react";

/* Global command palette — Ctrl+K / Cmd+K anywhere in the authed app.
   Built on the shadcn cmdk primitive that already ships in ui/command.jsx. */

const NAV_ITEMS = [
  { label: "Dashboard", to: "/dashboard", icon: LayoutDashboard },
  { label: "Projects", to: "/projects", icon: FolderOpen },
  { label: "Settings", to: "/settings", icon: Settings },
  { label: "Plan & billing", to: "/billing", icon: CreditCard },
  { label: "Support", to: "/support/tickets", icon: LifeBuoy },
  { label: "CI/CD & API docs", to: "/cicd", icon: GitBranch },
  { label: "Release notes", to: "/changelog", icon: BookOpen },
];

export default function CommandPalette() {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();

  useEffect(() => {
    const onOpen = () => setOpen(true);
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((v) => !v);
      }
    };
    window.addEventListener("greenlight:open-command-palette", onOpen);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("greenlight:open-command-palette", onOpen);
      window.removeEventListener("keydown", onKey);
    };
  }, []);

  const run = (fn) => {
    setOpen(false);
    fn();
  };

  return (
    <CommandDialog open={open} onOpenChange={setOpen}>
      <CommandInput placeholder="Jump to a page or run a command…" data-testid="command-palette-input" />
      <CommandList data-testid="command-palette-list">
        <CommandEmpty>No results.</CommandEmpty>
        <CommandGroup heading="Go to">
          {NAV_ITEMS.map(({ label, to, icon: Icon }) => (
            <CommandItem key={to} onSelect={() => run(() => navigate(to))}>
              <Icon size={15} className="mr-2 text-emerald-600" />
              {label}
            </CommandItem>
          ))}
        </CommandGroup>
        <CommandSeparator />
        <CommandGroup heading="Actions">
          <CommandItem onSelect={() => run(() => navigate("/projects?new=1"))}>
            <FolderPlus size={15} className="mr-2 text-emerald-600" />
            New project
            <CommandShortcut>create</CommandShortcut>
          </CommandItem>
          <CommandItem
            onSelect={() =>
              run(() => {
                const dark = !document.documentElement.classList.contains("dark");
                document.documentElement.classList.toggle("dark", dark);
                localStorage.setItem("theme", dark ? "dark" : "light");
              })
            }
          >
            <Moon size={15} className="mr-2 text-emerald-600" />
            Toggle dark mode
          </CommandItem>
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  );
}
