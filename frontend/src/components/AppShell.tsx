"use client";

import React from "react";
import { Grid3X3 } from "lucide-react";

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen flex flex-col bg-[var(--bg-page)] text-[var(--text-primary)]">
      <header className="sticky top-0 z-30 h-[56px] bg-[var(--bg-surface)] border-b border-[var(--border-neutral)] px-4 sm:px-6 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-[8px] bg-[var(--brand-primary)] text-white flex items-center justify-center shrink-0">
            <Grid3X3 className="w-4 h-4" />
          </div>
          <div className="leading-tight">
            <div className="text-[15px] font-semibold tracking-tight text-[var(--text-primary)]">
              SIRI BHOOVALAYA
            </div>
            <div className="text-[11px] text-[var(--text-secondary)]">
              Digital Traversal &amp; Decoding
            </div>
          </div>
        </div>
        <div className="text-[11px] font-mono-tech text-[var(--text-secondary)] hidden sm:block">
          Native Digital Chakra · Deterministic Engine
        </div>
      </header>

      <main className="flex-1 w-full max-w-[1440px] mx-auto px-4 sm:px-6 py-5">
        {children}
      </main>
    </div>
  );
}
