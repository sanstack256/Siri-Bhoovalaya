"use client";

import React, { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { ObsidianKnowledgeGraph } from "@/components/ObsidianKnowledgeGraph";

function GraphPageInner() {
  const sp = useSearchParams();
  const nodeId = sp.get("node");
  const modeParam = (sp.get("mode") || "").toUpperCase();
  const depthParam = Number(sp.get("depth") || "1");
  const validDepth = Number.isFinite(depthParam) ? Math.max(1, Math.min(4, depthParam)) : 1;

  return (
    <div className="w-full min-w-0 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-[18px] font-semibold tracking-tight">
            Siri Bhoovalaya Knowledge Graph
          </h1>
          <p className="text-[12px] text-[var(--text-secondary)]">
            Live Obsidian-style interactive network backed directly by FalkorDB — Putas, Chakras, Bandhas, Ślokas, Words, Lemmas, Concepts &amp; Historical Evidence.
          </p>
        </div>
      </div>

      <ObsidianKnowledgeGraph
        initialNodeId={nodeId}
        initialMode={modeParam === "LOCAL" || nodeId ? "LOCAL" : "GLOBAL"}
        initialDepth={validDepth}
      />
    </div>
  );
}

export default function KnowledgeGraphPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center text-[13px]">Loading Knowledge Graph...</div>}>
      <GraphPageInner />
    </Suspense>
  );
}
