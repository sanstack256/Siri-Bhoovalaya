"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  FileText,
  ScanLine,
  Grid3X3,
  History,
  Settings,
  Menu,
  X,
  BookOpen,
  Languages,
  Type,
  AudioLines,
  ScrollText,
  Library,
  Share2,
  Database,
  Compass,
  FileSearch,
  BookText,
  ShieldCheck,
  Activity,
  Hash,
} from "lucide-react";

const DIGITIZATION_NAV = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/digitization", label: "Digitization", icon: ScanLine },
  { href: "/matrix-explorer", label: "Matrix Explorer", icon: Grid3X3 },
  { href: "/decode", label: "Decode Workspace", icon: Compass },
  { href: "/processing-history", label: "Processing History", icon: History },
];

const RESEARCH_NAV = [
  { href: "/reference-pdf", label: "Reference PDF", icon: FileSearch },
  { href: "/poems", label: "Poem Corpus", icon: BookText },
  { href: "/research", label: "Research & Verify", icon: ShieldCheck },
];

const KNOWLEDGE_NAV = [
  { href: "/knowledge", label: "Historical Knowledge", icon: Database },
  { href: "/knowledge/reference-64", label: "1–64 Reference", icon: Hash },
  { href: "/knowledge/languages", label: "Languages", icon: Languages },
  { href: "/knowledge/scripts", label: "Scripts & Glyphs", icon: Type },
  { href: "/knowledge/phonetics", label: "Phonetic Catalogue", icon: AudioLines },
  { href: "/knowledge/witnesses", label: "Witness Catalogue", icon: ScrollText },
  { href: "/knowledge/sources", label: "Sources & Evidence", icon: Library },
  { href: "/knowledge/graph", label: "Knowledge Graph", icon: Share2 },
];

const SYSTEM_NAV = [
  { href: "/system-health", label: "System Health", icon: Activity },
  { href: "/settings", label: "Settings", icon: Settings },
];

const NAV_ITEMS = [...DIGITIZATION_NAV, ...RESEARCH_NAV, ...KNOWLEDGE_NAV, ...SYSTEM_NAV];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);

  const isActive = (href: string) => {
    if (href === "/" || href === "/knowledge") return pathname === href;
    return pathname === href || pathname.startsWith(`${href}/`);
  };

  const currentNav =
    NAV_ITEMS.find((item) => isActive(item.href)) || NAV_ITEMS[0];

  return (
    <div className="min-h-screen flex bg-[var(--bg-page)] text-[var(--text-primary)]">
      {/* Desktop Fixed Sidebar (248px) */}
      <aside className="hidden lg:flex lg:flex-col lg:w-[248px] lg:fixed lg:inset-y-0 bg-[var(--bg-surface)] border-r border-[var(--border-neutral)] z-30">
        <div className="h-[64px] px-5 flex items-center gap-3 border-b border-[var(--border-neutral)]">
          <div className="w-8 h-8 rounded-[8px] bg-[var(--brand-primary)] text-white flex items-center justify-center shrink-0">
            <BookOpen className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <div className="text-[14px] font-semibold tracking-tight text-[var(--text-primary)] truncate">
              Siri Bhoovalaya
            </div>
            <div className="text-[11px] text-[var(--text-secondary)] truncate">
              Archival Intelligence
            </div>
          </div>
        </div>

        <nav className="flex-1 p-3 flex flex-col gap-1 overflow-y-auto" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = isActive(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`h-[40px] px-3 rounded-[8px] flex items-center gap-3 text-[14px] font-medium transition-colors ${
                  active
                    ? "bg-[var(--brand-surface-light)] text-[var(--brand-text-deep)] border border-[var(--brand-border)]"
                    : "text-[var(--text-secondary)] hover:bg-[var(--bg-surface-secondary)] hover:text-[var(--text-primary)] border border-transparent"
                }`}
              >
                <Icon
                  className={`w-4 h-4 shrink-0 ${
                    active ? "text-[var(--brand-primary)]" : "text-[var(--text-secondary)]"
                  }`}
                />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="p-4 border-t border-[var(--border-neutral)]">
          <div className="text-[11px] text-[var(--text-secondary)] font-mono-tech">
            Stage 1–5 · Production Core
          </div>
          <div className="text-[11px] text-[var(--text-secondary)] mt-0.5">
            Evidence-first archival pipeline
          </div>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-[#252735]/40"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative w-[248px] max-w-[80vw] bg-[var(--bg-surface)] h-full border-r border-[var(--border-neutral)] flex flex-col z-10">
            <div className="h-[64px] px-5 flex items-center justify-between border-b border-[var(--border-neutral)]">
              <div className="flex items-center gap-2">
                <BookOpen className="w-4 h-4 text-[var(--brand-primary)]" />
                <span className="font-semibold text-[14px]">Siri Bhoovalaya</span>
              </div>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                className="p-1.5 rounded-[8px] hover:bg-[var(--bg-surface-secondary)]"
                aria-label="Close navigation"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <nav className="p-3 flex flex-col gap-1">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const active = isActive(item.href);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setMobileOpen(false)}
                    className={`h-[40px] px-3 rounded-[8px] flex items-center gap-3 text-[14px] font-medium ${
                      active
                        ? "bg-[var(--brand-surface-light)] text-[var(--brand-text-deep)] border border-[var(--brand-border)]"
                        : "text-[var(--text-secondary)] hover:bg-[var(--bg-surface-secondary)]"
                    }`}
                  >
                    <Icon className="w-4 h-4 shrink-0" />
                    <span>{item.label}</span>
                  </Link>
                );
              })}
            </nav>
          </aside>
        </div>
      )}

      {/* Main Column */}
      <div className="flex-1 lg:pl-[248px] flex flex-col min-w-0">
        {/* Top Header (64px) */}
        <header className="h-[64px] bg-[var(--bg-surface)] border-b border-[var(--border-neutral)] px-4 lg:px-8 flex items-center justify-between sticky top-0 z-20">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="lg:hidden p-2 rounded-[8px] border border-[var(--border-neutral)] hover:bg-[var(--bg-surface-secondary)]"
              aria-label="Open navigation"
            >
              <Menu className="w-4 h-4" />
            </button>
            <span className="text-[15px] font-semibold text-[var(--text-primary)] truncate">
              {currentNav.label}
            </span>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-[12px] text-[var(--text-secondary)] hidden sm:inline font-mono-tech">
              FalkorDB · PostgreSQL · MinIO
            </span>
          </div>
        </header>

        {/* Content Area (32px horizontal, 28px vertical padding on desktop) */}
        <main className="flex-1 px-4 py-5 lg:px-[32px] lg:py-[28px] max-w-[1440px] w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  );
}
