import React from "react";
import AppLayout from "./AppLayout";
import { MarketingTopNav, MarketingFooter } from "./MarketingChrome";
import { useAuth } from "../lib/AuthContext";

// Wraps a page with the correct chrome based on auth state:
//  - signed-in users see the full app shell (sidebar, user menu, version badge)
//  - anonymous visitors see the marketing top-nav + footer so /changelog and
//    /cicd feel like part of the public site (and are indexable).
export default function DocsShell({ children, activeHash }) {
  const { isAuthed, loading } = useAuth();
  if (loading) {
    return (
      <div className="min-h-screen bg-white flex items-center justify-center text-xs font-mono text-gray-400">
        Loading…
      </div>
    );
  }
  if (isAuthed) return <AppLayout>{children}</AppLayout>;
  return (
    <div className="min-h-screen bg-white dark:bg-gray-950 text-gray-900 dark:text-gray-100 flex flex-col">
      <MarketingTopNav activeHash={activeHash} />
      <main className="flex-1" data-testid="docs-main">
        {children}
      </main>
      <MarketingFooter />
    </div>
  );
}
