"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Database,
  Languages,
  Type,
  AudioLines,
  ScrollText,
  Library,
  Share2,
  Download,
  RefreshCw,
  Hash,
} from "lucide-react";
import { knowledgeApi, type KnowledgeOverview } from "@/lib/knowledgeApi";

export default function HistoricalKnowledgeDashboard() {
  const [stats, setStats] = useState<KnowledgeOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [importing, setImporting] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setStats(await knowledgeApi.getOverview());
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleSeedImport = async () => {
    setImporting(true);
    setMessage(null);
    try {
      const res = await knowledgeApi.importDefaultSeed();
      setMessage(
        `Idempotent research seed imported: ${JSON.stringify(res.report.created || {})}`
      );
      await load();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Seed import failed.");
    } finally {
      setImporting(false);
    }
  };

  const cards = stats
    ? [
        {
          label: "1–64 Reference Entries",
          value: stats.reference_64_entries ?? 0,
          href: "/knowledge/reference-64",
          icon: Hash,
        },
        {
          label: "1–64 Approved",
          value: stats.reference_64_approved ?? 0,
          href: "/knowledge/reference-64",
          icon: Hash,
        },
        {
          label: "Numeric Mappings",
          value: stats.numeric_mappings ?? 0,
          href: "/knowledge/phonetics",
          icon: AudioLines,
        },
        {
          label: "Graphemes",
          value: stats.graphemes ?? 0,
          href: "/knowledge/phonetics",
          icon: Type,
        },
        { label: "Languages", value: stats.languages, href: "/knowledge/languages", icon: Languages },
        { label: "Language Varieties", value: stats.language_varieties, href: "/knowledge/languages", icon: Languages },
        { label: "Scripts", value: stats.scripts, href: "/knowledge/scripts", icon: Type },
        { label: "Script Characters", value: stats.script_characters, href: "/knowledge/scripts", icon: Type },
        { label: "Glyph Variants", value: stats.glyph_variants, href: "/knowledge/scripts", icon: Type },
        { label: "Phonetic Units", value: stats.phonetic_units, href: "/knowledge/phonetics", icon: AudioLines },
        { label: "Mula-Varna Records", value: stats.mula_varnas, href: "/knowledge/phonetics", icon: AudioLines },
        { label: "Historical Witnesses", value: stats.historical_witnesses, href: "/knowledge/witnesses", icon: ScrollText },
        { label: "Sources", value: stats.sources, href: "/knowledge/sources", icon: Library },
        { label: "Passages", value: stats.passages, href: "/knowledge/witnesses", icon: ScrollText },
        { label: "Verified Claims", value: stats.verified_claims, href: "/knowledge/sources", icon: Database },
        { label: "Contradictory Evidence", value: stats.contradictory_claims, href: "/knowledge/sources", icon: Library },
      ]
    : [];

  return (
    <div className="flex flex-col gap-[28px]">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-main-heading">Historical Knowledge Intelligence</h1>
          <p className="text-secondary-ui mt-1">
            Source-backed catalogues for historical languages, scripts, glyphs, witnesses, claims, and the FalkorDB Knowledge Graph.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button type="button" onClick={load} className="btn-secondary btn-compact">
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>
          <button
            type="button"
            disabled={importing}
            onClick={handleSeedImport}
            className="btn-accent btn-compact"
          >
            <Download className="w-3.5 h-3.5" />
            {importing ? "Importing…" : "Import Initial Research Categories"}
          </button>
          <Link href="/knowledge/reference-64" className="btn-secondary btn-compact">
            <Hash className="w-3.5 h-3.5" />
            1–64 Reference
          </Link>
          <Link href="/knowledge/graph" className="btn-primary btn-compact">
            <Share2 className="w-3.5 h-3.5" />
            Open Knowledge Graph
          </Link>
        </div>
      </div>

      {message && (
        <div className="panel-compact bg-[var(--brand-surface-light)] border-[var(--brand-border)] text-[var(--brand-text-deep)] text-[12px] font-mono-tech">
          {message}
        </div>
      )}

      {loading ? (
        <div className="panel-surface text-[var(--text-secondary)]">Loading knowledge metrics…</div>
      ) : (
        <>
          <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {cards.map((c) => {
              const Icon = c.icon;
              return (
                <Link
                  key={c.label}
                  href={c.href}
                  className="panel-surface flex flex-col justify-between gap-3 hover:border-[var(--brand-primary)] transition-colors"
                >
                  <div className="flex items-center justify-between text-[var(--text-secondary)]">
                    <span className="text-[12px] font-medium">{c.label}</span>
                    <Icon className="w-4 h-4 text-[var(--brand-primary)]" />
                  </div>
                  <div className="text-[24px] font-semibold font-mono-tech text-[var(--text-primary)]">
                    {c.value.toLocaleString()}
                  </div>
                </Link>
              );
            })}
          </section>

          {stats && (
            <section className="panel-surface grid grid-cols-1 md:grid-cols-3 gap-4">
              <div>
                <div className="text-[12px] font-semibold text-[var(--text-secondary)]">
                  Pending Human Reviews
                </div>
                <div className="text-[20px] font-semibold font-mono-tech mt-1">
                  {stats.pending_reviews}
                </div>
                <p className="text-metadata mt-1">
                  Unapproved records remain strictly isolated from the trusted FalkorDB graph projection.
                </p>
              </div>
              <div>
                <div className="text-[12px] font-semibold text-[var(--text-secondary)]">
                  FalkorDB Outbox Queue
                </div>
                <div className="text-[20px] font-semibold font-mono-tech mt-1">
                  {stats.outbox_pending} pending · {stats.outbox_failed} failed
                </div>
                <p className="text-metadata mt-1">
                  PostgreSQL owns transactional state; FalkorDB syncs via durable outbox reconciliation.
                </p>
              </div>
              <div>
                <div className="text-[12px] font-semibold text-[var(--text-secondary)]">
                  Optional Qdrant Vector Retrieval
                </div>
                <div className="text-[14px] font-semibold font-mono-tech mt-1">
                  {stats.qdrant_status.enabled ? "Enabled" : "Prepared (Inactive)"}
                </div>
                <p className="text-metadata mt-1">{stats.qdrant_status.note}</p>
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
