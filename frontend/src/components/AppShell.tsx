"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Compass, GitBranch, Grid3X3, Layers } from "lucide-react";

const NAV_ITEMS = [
  { href: "/", label: "Chakra Decoder", icon: Grid3X3 },
  { href: "/collection", label: "Collection", icon: Layers },
  { href: "/graph", label: "Knowledge Graph", icon: GitBranch },
  { href: "/discover", label: "Discovery", icon: Compass },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();

  return (
    <div className="min-h-screen flex flex-col bg-[var(--bg-page)] text-[var(--text-primary)]">
      <header className="sticky top-0 z-30 h-[56px] bg-[var(--bg-surface)] border-b border-[var(--border-neutral)] px-4 sm:px-6 flex items-center justify-between gap-4">
        <Link href="/" className="flex items-center gap-2.5 shrink-0">
          <div className="w-8 h-8 rounded-[8px] bg-[var(--brand-primary)] text-white flex items-center justify-center shrink-0">
            <Grid3X3 className="w-4 h-4" />
          </div>
          <div className="leading-tight">
            <div className="text-[15px] font-semibold tracking-tight text-[var(--text-primary)]">
              SIRI BHOOVALAYA
            </div>
            <div className="text-[11px] text-[var(--text-secondary)]">
              Digital Traversal &amp; Intelligence
            </div>
          </div>
        </Link>

        <nav className="flex items-center gap-1" aria-label="Primary Workspace Navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active =
              item.href === "/" ? pathname === "/" : pathname?.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`h-8 px-3 rounded-[6px] text-[12.5px] font-medium inline-flex items-center gap-1.5 transition-colors ${
                  active
                    ? "bg-[var(--brand-primary)] text-white"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-surface-secondary)]"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="text-[11px] font-mono-tech text-[var(--text-secondary)] hidden lg:block">
          FalkorDB Knowledge Engine · 64 Mūla Varṇas
        </div>
      </header>

      <main className="flex-1 w-full max-w-[1440px] mx-auto px-4 sm:px-6 py-5">
        {children}
      </main>
    </div>
  );
}
