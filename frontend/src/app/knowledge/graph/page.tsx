"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw, Share2 } from "lucide-react";
import { knowledgeApi, type GraphExploreResponse } from "@/lib/knowledgeApi";
import { StatusBadge } from "@/components/StatusBadge";

const NODE_COLORS: Record<string, string> = {
  Language: "#454A80",
  LanguageVariety: "#62699C",
  Script: "#30365F",
  ScriptCharacter: "#62699C",
  Grapheme: "#5B6399",
  GlyphVariant: "#B96835",
  GlyphExemplar: "#C87A45",
  NumericValue: "#1E6F5C",
  SymbolReferenceEntry: "#289672",
  NumericPhoneticMapping: "#29BB89",
  PhoneticUnit: "#3B5998",
  MulaVarna: "#8E44AD",
  HistoricalWitness: "#B96835",
  Source: "#252735",
  HistoricalClaim: "#9D542B",
  HistoricalPeriod: "#747581",
  Region: "#454A80",
  ReviewRecord: "#4E6E81",
};

export default function KnowledgeGraphExplorerPage() {
  const [graph, setGraph] = useState<GraphExploreResponse | null>(null);
  const [depth, setDepth] = useState(1);
  const [labelFilter, setLabelFilter] = useState("");
  const [languageId, setLanguageId] = useState("");
  const [scriptId, setScriptId] = useState("");
  const [periodId, setPeriodId] = useState("");
  const [numericLookup, setNumericLookup] = useState("");

  const [languages, setLanguages] = useState<Array<Record<string, unknown>>>([]);
  const [scripts, setScripts] = useState<Array<Record<string, unknown>>>([]);
  const [periods, setPeriods] = useState<Array<Record<string, unknown>>>([]);

  const [selectedNode, setSelectedNode] = useState<{
    key: string;
    label: string;
    id: string;
    title: string;
  } | null>(null);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      knowledgeApi.listLanguages(),
      knowledgeApi.listScripts(),
      knowledgeApi.listPeriods(),
    ]).then(([l, s, p]) => {
      setLanguages(l.items);
      setScripts(s.items);
      setPeriods(p.items);
    });
  }, []);

  const load = useCallback(
    async (seedLabel?: string, seedId?: string) => {
      setLoading(true);
      try {
        if (!seedLabel && numericLookup.trim()) {
          const num = Number(numericLookup.trim());
          if (!Number.isNaN(num) && num >= 1) {
            const res = await knowledgeApi.exploreNumericSubgraph(num);
            setGraph(res);
            return;
          }
        }
        const res = await knowledgeApi.exploreGraph({
          seedLabel,
          seedId,
          periodId: !seedLabel && periodId ? periodId : undefined,
          languageId: !seedLabel && languageId ? languageId : undefined,
          scriptId: !seedLabel && scriptId ? scriptId : undefined,
          labelFilter: !seedLabel && labelFilter ? labelFilter : undefined,
          depth,
          limit: 80,
        });
        setGraph(res);
      } finally {
        setLoading(false);
      }
    },
    [depth, periodId, languageId, scriptId, labelFilter, numericLookup]
  );

  useEffect(() => {
    load();
  }, [load]);

  const handleReconcile = async () => {
    const res = await knowledgeApi.reconcileGraph();
    setNotice(`Outbox reconciled: ${JSON.stringify(res)}`);
    await load();
  };

  const positioned = useMemo(() => {
    if (!graph) return new Map<string, { x: number; y: number }>();
    const map = new Map<string, { x: number; y: number }>();
    const n = Math.max(1, graph.nodes.length);
    const cx = 360;
    const cy = 240;
    const r = Math.min(190, 80 + n * 10);
    graph.nodes.forEach((node, i) => {
      const ang = (2 * Math.PI * i) / n - Math.PI / 2;
      map.set(node.key, {
        x: Math.round(cx + r * Math.cos(ang)),
        y: Math.round(cy + r * Math.sin(ang)),
      });
    });
    return map;
  }, [graph]);

  const relatedEdges = useMemo(() => {
    if (!graph || !selectedNode) return [];
    return graph.edges.filter(
      (e) => e.source === selectedNode.key || e.target === selectedNode.key
    );
  }, [graph, selectedNode]);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-main-heading">FalkorDB Knowledge Graph Explorer</h1>
          <p className="text-secondary-ui mt-1">
            Bounded, provenance-backed traversal across approved Numeric Values, 1–64 Reference Entries,
            Mula-Varnas, Phonetic Units, Scripts, Languages, Witnesses, Sources, and Claims.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            className="input-standard !w-auto font-mono-tech text-[12px]"
            value={depth}
            onChange={(e) => setDepth(Number(e.target.value))}
          >
            <option value={1}>Depth 1</option>
            <option value={2}>Depth 2 (Bounded)</option>
          </select>
          <button type="button" onClick={handleReconcile} className="btn-secondary btn-compact">
            <Share2 className="w-3.5 h-3.5" />
            Sync Outbox
          </button>
          <button type="button" onClick={() => load()} className="btn-primary btn-compact">
            <RefreshCw className="w-3.5 h-3.5" />
            Reload Graph
          </button>
        </div>
      </div>

      {/* Period / Language / Script / Entity / Numeric Filters */}
      <div className="panel-compact grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
        <select
          className="input-standard text-[12px]"
          value={periodId}
          onChange={(e) => {
            setPeriodId(e.target.value);
            setNumericLookup("");
          }}
        >
          <option value="">Filter by Period…</option>
          {periods.map((p) => (
            <option key={String(p.id)} value={String(p.id)}>
              {String(p.canonical_name)}
            </option>
          ))}
        </select>
        <select
          className="input-standard text-[12px]"
          value={languageId}
          onChange={(e) => {
            setLanguageId(e.target.value);
            setNumericLookup("");
          }}
        >
          <option value="">Filter by Language…</option>
          {languages.map((l) => (
            <option key={String(l.id)} value={String(l.id)}>
              {String(l.canonical_name)}
            </option>
          ))}
        </select>
        <select
          className="input-standard text-[12px]"
          value={scriptId}
          onChange={(e) => {
            setScriptId(e.target.value);
            setNumericLookup("");
          }}
        >
          <option value="">Filter by Script…</option>
          {scripts.map((s) => (
            <option key={String(s.id)} value={String(s.id)}>
              {String(s.canonical_name)}
            </option>
          ))}
        </select>
        <select
          className="input-standard text-[12px]"
          value={labelFilter}
          onChange={(e) => {
            setLabelFilter(e.target.value);
            setNumericLookup("");
          }}
        >
          <option value="">Filter by Entity Type…</option>
          <option value="NumericValue">NumericValue</option>
          <option value="SymbolReferenceEntry">SymbolReferenceEntry</option>
          <option value="NumericPhoneticMapping">NumericPhoneticMapping</option>
          <option value="MulaVarna">MulaVarna</option>
          <option value="PhoneticUnit">PhoneticUnit</option>
          <option value="Grapheme">Grapheme</option>
          <option value="Script">Script</option>
          <option value="Language">Language</option>
          <option value="HistoricalClaim">HistoricalClaim</option>
        </select>
        <input
          className="input-standard text-[12px] font-mono-tech"
          type="number"
          min={1}
          max={64}
          placeholder="Numeric # (1–64) subgraph"
          value={numericLookup}
          onChange={(e) => setNumericLookup(e.target.value)}
        />
      </div>

      {notice && (
        <div className="panel-compact bg-[var(--brand-surface-light)] border-[var(--brand-border)] text-[var(--brand-text-deep)] text-[12px] font-mono-tech">
          {notice}
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-[1fr_340px] gap-4 items-start">
        <div className="panel-surface p-0 overflow-hidden">
          <div className="px-4 py-2.5 bg-[var(--bg-surface-secondary)] border-b border-[var(--border-neutral)] flex items-center justify-between text-[12px] font-mono-tech">
            <span>
              {graph ? `${graph.nodes.length} nodes · ${graph.edges.length} relationships` : "Loading…"}
            </span>
            {graph && <span>FalkorDB query: {graph.latency_ms} ms</span>}
          </div>

          {loading ? (
            <div className="p-8 text-secondary-ui">Querying FalkorDB…</div>
          ) : !graph || graph.nodes.length === 0 ? (
            <div className="p-10 text-center text-secondary-ui">
              No approved relationships matched this filter in FalkorDB yet. Approve records in 1–64 Reference,
              Phonetics, Languages, Scripts, Witnesses, or Sources to project them here.
            </div>
          ) : (
            <div className="bg-[var(--bg-page)] overflow-auto">
              <svg viewBox="0 0 720 480" className="w-full h-[480px] block">
                {graph.edges.map((e) => {
                  const s = positioned.get(e.source);
                  const t = positioned.get(e.target);
                  if (!s || !t) return null;
                  const mx = (s.x + t.x) / 2;
                  const my = (s.y + t.y) / 2;
                  const isContra = e.type === "CONTRADICTED_BY";
                  return (
                    <g key={e.id}>
                      <line
                        x1={s.x}
                        y1={s.y}
                        x2={t.x}
                        y2={t.y}
                        stroke={isContra ? "#B96835" : "#D7D9E8"}
                        strokeWidth={isContra ? 2 : 1.5}
                        strokeDasharray={isContra ? "4 2" : undefined}
                      />
                      <text
                        x={mx}
                        y={my - 4}
                        textAnchor="middle"
                        fontSize={9}
                        fill="#747581"
                        fontFamily="var(--font-ibm-plex-mono), monospace"
                      >
                        {e.type}
                      </text>
                    </g>
                  );
                })}

                {graph.nodes.map((node) => {
                  const pos = positioned.get(node.key);
                  if (!pos) return null;
                  const fill = NODE_COLORS[node.label] || "#454A80";
                  const isSel = selectedNode?.key === node.key;
                  return (
                    <g
                      key={node.key}
                      onClick={() => setSelectedNode(node)}
                      style={{ cursor: "pointer" }}
                    >
                      <circle
                        cx={pos.x}
                        cy={pos.y}
                        r={isSel ? 20 : 16}
                        fill={fill}
                        stroke={isSel ? "#B96835" : "#FFFFFF"}
                        strokeWidth={isSel ? 3 : 2}
                      />
                      <text
                        x={pos.x}
                        y={pos.y + 30}
                        textAnchor="middle"
                        fontSize={10}
                        fontWeight={600}
                        fill="#252735"
                      >
                        {node.title.slice(0, 22)}
                      </text>
                      <text
                        x={pos.x}
                        y={pos.y + 41}
                        textAnchor="middle"
                        fontSize={9}
                        fill="#747581"
                        fontFamily="var(--font-ibm-plex-mono), monospace"
                      >
                        {node.label}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>
          )}
        </div>

        {/* Provenance Inspector Panel */}
        <div className="panel-compact flex flex-col gap-3">
          <h2 className="text-subheading">Node & Provenance Inspector</h2>
          {!selectedNode ? (
            <p className="text-secondary-ui">
              Click any node in the FalkorDB graph to inspect its database identifier, connected relationships,
              and source provenance.
            </p>
          ) : (
            <>
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-[14px]">{selectedNode.title}</span>
                <StatusBadge status={selectedNode.label} compact />
              </div>
              <div className="text-metadata font-mono-tech">ID: {selectedNode.id}</div>
              <button
                type="button"
                onClick={() => load(selectedNode.label, selectedNode.id)}
                className="btn-secondary btn-compact w-full"
              >
                Expand Subgraph Around Node
              </button>
              <div className="text-[12px] font-semibold pt-2 border-t border-[var(--border-neutral)]">
                Connected Relationships ({relatedEdges.length})
              </div>
              <div className="flex flex-col gap-1.5 max-h-[260px] overflow-auto">
                {relatedEdges.map((e) => (
                  <div
                    key={e.id}
                    className="p-2 rounded-[6px] bg-[var(--bg-page)] border border-[var(--border-neutral)] text-[11px] font-mono-tech"
                  >
                    <div className="font-semibold text-[var(--brand-text-deep)]">{e.type}</div>
                    <div className="text-[var(--text-secondary)]">
                      {e.source} → {e.target}
                    </div>
                    {e.source_id && (
                      <div className="text-[var(--accent-hover)]">Source: {e.source_id}</div>
                    )}
                    {e.reviewer_status && (
                      <div className="text-[var(--text-secondary)]">Status: {e.reviewer_status}</div>
                    )}
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
