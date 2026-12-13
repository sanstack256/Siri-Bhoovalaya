"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Play,
  ShieldCheck,
  RefreshCw,
  Compass,
  GitCompare,
  Pause,
  SkipBack,
  SkipForward,
  KeyRound,
  BookOpen,
} from "lucide-react";
import { api } from "@/lib/api";
import { decodeApi } from "@/lib/decodeApi";
import type { Artifact, Matrix, MatrixCell, MatrixVersion } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

const CELL_SZ = 36;
const HDR_SZ = 26;

type SelectionKind =
  | "SINGLE_CELL"
  | "ROW"
  | "COLUMN"
  | "REGION"
  | "SUBMATRIX"
  | "FULL_CAKRA";

export default function DecodeWorkspacePage() {
  const [artifacts, setArtifacts] = useState<Artifact[]>([]);
  const [selectedArtifactId, setSelectedArtifactId] = useState("");
  const [matrices, setMatrices] = useState<Matrix[]>([]);
  const [selectedMatrixId, setSelectedMatrixId] = useState("");
  const [versions, setVersions] = useState<MatrixVersion[]>([]);
  const [selectedVersionId, setSelectedVersionId] = useState("");
  const [cells, setCells] = useState<MatrixCell[]>([]);

  // Position & extent selection
  const [startCoord, setStartCoord] = useState<[number, number]>([1, 1]);
  const [endCoord, setEndCoord] = useState<[number, number]>([3, 3]);
  const [selectionKind, setSelectionKind] = useState<SelectionKind>("SINGLE_CELL");
  const [submatrixIdx, setSubmatrixIdx] = useState<number>(1);
  const [insights, setInsights] = useState<Record<string, unknown> | null>(null);

  // Formal specs + Keys + Separated Bandhas
  const [specs, setSpecs] = useState<Array<Record<string, unknown>>>([]);
  const [showSpecs, setShowSpecs] = useState(false);
  const [showTestFixtures, setShowTestFixtures] = useState(false);
  const [bandhas, setBandhas] = useState<Array<Record<string, unknown>>>([]);
  const [selectedBandhaVersionId, setSelectedBandhaVersionId] = useState("");
  const [keys, setKeys] = useState<Array<Record<string, unknown>>>([]);
  const [chapterKeyId, setChapterKeyId] = useState("");
  const [submatrixKeyId, setSubmatrixKeyId] = useState("");
  const [bandhaParamsText, setBandhaParamsText] = useState("{}");

  // New key form
  const [newKeyKind, setNewKeyKind] = useState<"CHAPTER_KEY" | "SUBMATRIX_KEY">("CHAPTER_KEY");
  const [newKeyName, setNewKeyName] = useState("");
  const [newKeyValue, setNewKeyValue] = useState("");

  // Mapping & Composition selectors
  const [mappingMode, setMappingMode] = useState<"NONE" | "STAGE2_KNOWLEDGE" | "MAPPING_SET">("STAGE2_KNOWLEDGE");
  const [mappings, setMappings] = useState<Array<Record<string, unknown>>>([]);
  const [selectedMappingVersionId, setSelectedMappingVersionId] = useState("");
  const [compRuleSets, setCompRuleSets] = useState<Array<Record<string, unknown>>>([]);
  const [selectedCompRuleVersionId, setSelectedCompRuleVersionId] = useState("");

  // Backend-authoritative traversal + animation + comparison
  const [previewPath, setPreviewPath] = useState<number[][]>([]);
  const [previewSteps, setPreviewSteps] = useState<Array<Record<string, unknown>>>([]);
  const [playbackIdx, setPlaybackIdx] = useState<number | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);

  const [activeRun, setActiveRun] = useState<Record<string, unknown> | null>(null);
  const [recentRuns, setRecentRuns] = useState<Array<Record<string, unknown>>>([]);
  const [compareRunBId, setCompareRunBId] = useState("");
  const [compareResult, setCompareResult] = useState<Record<string, unknown> | null>(null);
  const [compareAltPath, setCompareAltPath] = useState<number[][]>([]);
  const [selectedTraceStep, setSelectedTraceStep] = useState<Record<string, unknown> | null>(null);
  const [reproResult, setReproResult] = useState<Record<string, unknown> | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadBase = useCallback(async () => {
    const [artRes, mRes, specRes, bRes, kRes, mapRes, compRes, runRes] = await Promise.all([
      api.listArtifacts(),
      api.listMatrices(selectedArtifactId ? { artifact_id: selectedArtifactId } : undefined),
      decodeApi.getSpecifications(),
      decodeApi.listBandhas(showTestFixtures),
      decodeApi.listKeys(),
      decodeApi.listMappings(),
      decodeApi.listCompositionRules(),
      decodeApi.listDecodeRuns(),
    ]);
    setArtifacts(artRes.items);
    setMatrices(mRes.items);
    if (!selectedMatrixId && mRes.items.length > 0) {
      setSelectedMatrixId(mRes.items[0].id);
    } else if (mRes.items.length > 0 && !mRes.items.some((x) => x.id === selectedMatrixId)) {
      setSelectedMatrixId(mRes.items[0].id);
    }
    setSpecs(specRes.items);
    setBandhas(bRes.items);
    const allVersions = bRes.items.flatMap((b) => (b.versions as Array<Record<string, unknown>>) || []);
    if (allVersions.length === 0) {
      setSelectedBandhaVersionId("");
    } else if (!selectedBandhaVersionId || !allVersions.some((v) => String(v.id) === selectedBandhaVersionId)) {
      setSelectedBandhaVersionId(String(allVersions[0].id));
    }
    setKeys(kRes.items);
    setMappings(mapRes.items);
    setCompRuleSets(compRes.items);
    setRecentRuns(runRes.items);
  }, [selectedArtifactId, selectedMatrixId, selectedBandhaVersionId, showTestFixtures]);

  useEffect(() => {
    loadBase();
  }, [loadBase]);

  useEffect(() => {
    if (!selectedMatrixId) return;
    Promise.all([
      api.listMatrixVersions(selectedMatrixId),
      api.getMatrixCells(selectedMatrixId),
    ]).then(([vers, cRes]) => {
      setVersions(vers);
      if (vers.length > 0) setSelectedVersionId(vers[0].id);
      setCells(cRes.cells);
    });
  }, [selectedMatrixId]);

  useEffect(() => {
    if (!isPlaying || previewPath.length === 0) return;
    const timer = setInterval(() => {
      setPlaybackIdx((prev) => {
        const cur = prev === null ? 0 : prev + 1;
        if (cur >= previewPath.length - 1) {
          setIsPlaying(false);
          return previewPath.length - 1;
        }
        return cur;
      });
    }, 220);
    return () => clearInterval(timer);
  }, [isPlaying, previewPath.length]);

  const activeMatrix = matrices.find((m) => m.id === selectedMatrixId) || null;

  const selectionDef = useMemo(() => {
    if (selectionKind === "REGION") {
      return {
        end_row: Math.max(startCoord[0], endCoord[0]),
        end_col: Math.max(startCoord[1], endCoord[1]),
      };
    }
    if (selectionKind === "SUBMATRIX") {
      return { submatrix_index: submatrixIdx };
    }
    return undefined;
  }, [selectionKind, startCoord, endCoord, submatrixIdx]);

  const handleSelectCell = async (r: number, c: number) => {
    setStartCoord([r, c]);
    if (!activeMatrix || !selectedVersionId) return;
    try {
      const posRes = await decodeApi.createPosition({
        matrix_id: activeMatrix.id,
        matrix_version_id: selectedVersionId,
        row_no: r,
        col_no: c,
        selection_kind: selectionKind,
        selection_definition_json: selectionDef,
      });
      const ins = await decodeApi.getPositionInsights(String(posRes.item.id), 1);
      setInsights(ins);
    } catch {
      // ignore transient invalid extent during multi-click
    }
  };

  const parseParams = (): Record<string, unknown> => {
    try {
      return JSON.parse(bandhaParamsText || "{}") as Record<string, unknown>;
    } catch {
      return {};
    }
  };

  const handlePreview = async () => {
    if (!selectedVersionId || !selectedBandhaVersionId) {
      setNotice("Select a Matrix Version and an available Bandha Version first.");
      return;
    }
    setNotice(null);
    try {
      const res = await decodeApi.previewPath({
        matrix_version_id: selectedVersionId,
        start_row: startCoord[0],
        start_col: startCoord[1],
        bandha_version_id: selectedBandhaVersionId,
        params: parseParams(),
        selection_kind: selectionKind,
        selection_definition_json: selectionDef,
        chapter_key_id: chapterKeyId || undefined,
        submatrix_key_id: submatrixKeyId || undefined,
      });
      setPreviewPath((res.coordinates as number[][]) || []);
      setPreviewSteps((res.steps as Array<Record<string, unknown>>) || []);
      setPlaybackIdx(null);
      setIsPlaying(false);
      const val = (res.validation as Record<string, unknown>) || {};
      setNotice(
        `Backend preview path generated (${(res.coordinates as number[][]).length} steps, valid=${String(
          val.valid
        )}, direction changes=${String(val.direction_changes ?? 0)}). Preview only.`
      );
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Preview failed.");
    }
  };

  const handleExecuteDecode = async () => {
    if (!activeMatrix || !selectedVersionId || !selectedBandhaVersionId) {
      setNotice("Select a Matrix Version and a Bandha Version to execute decode.");
      return;
    }
    setNotice(null);
    setReproResult(null);
    try {
      const posRes = await decodeApi.createPosition({
        matrix_id: activeMatrix.id,
        matrix_version_id: selectedVersionId,
        row_no: startCoord[0],
        col_no: startCoord[1],
        selection_kind: selectionKind,
        selection_definition_json: selectionDef,
      });
      const runRes = await decodeApi.createDecodeRun({
        position_id: String(posRes.item.id),
        bandha_version_id: selectedBandhaVersionId,
        params: parseParams(),
        mapping_version_id: mappingMode === "MAPPING_SET" ? selectedMappingVersionId || undefined : undefined,
        use_stage2_mappings: mappingMode === "STAGE2_KNOWLEDGE",
        composition_rule_version_id: selectedCompRuleVersionId || undefined,
        chapter_key_id: chapterKeyId || undefined,
        submatrix_key_id: submatrixKeyId || undefined,
        allow_synthetic_or_draft: showTestFixtures,
      });
      setActiveRun(runRes.item);
      setPreviewPath(((runRes.item.traversal_json as Record<string, unknown>)?.coordinates as number[][]) || []);
      setPreviewSteps(((runRes.item.extraction_json as Record<string, unknown>)?.steps as Array<Record<string, unknown>>) || []);
      setPlaybackIdx(null);
      setNotice(
        `DecodeRun ${String(runRes.item.id).slice(0, 8)} completed (${String(runRes.item.output_status)}).`
      );
      await loadBase();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Decode execution failed.");
    }
  };

  const handleReproduce = async () => {
    if (!activeRun) return;
    const res = await decodeApi.reproduceRun(String(activeRun.id));
    setReproResult(res);
  };

  const handleCreateKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newKeyName.trim() || !newKeyValue.trim()) return;
    await decodeApi.createKey({
      key_kind: newKeyKind,
      key_name: newKeyName.trim(),
      key_value: newKeyValue.trim(),
      matrix_id: activeMatrix?.id,
      key_value_json:
        newKeyKind === "SUBMATRIX_KEY" && !Number.isNaN(Number(newKeyValue))
          ? { submatrix_index: Number(newKeyValue) }
          : undefined,
    });
    setNewKeyName("");
    setNewKeyValue("");
    setNotice("Created Decoding Key as DRAFT.");
    await loadBase();
  };

  const handleCompareRuns = async () => {
    if (!activeRun || !compareRunBId) return;
    const res = await decodeApi.compareRuns(String(activeRun.id), compareRunBId);
    setCompareResult(res);
    const other = recentRuns.find((r) => String(r.id) === compareRunBId);
    setCompareAltPath(((other?.traversal_json as Record<string, unknown>)?.coordinates as number[][]) || []);
  };

  const cellMap = new Map<string, MatrixCell>();
  cells.forEach((c) => cellMap.set(`${c.row_number}:${c.column_number}`, c));

  const visiblePath = playbackIdx !== null ? previewPath.slice(0, playbackIdx + 1) : previewPath;
  const activePlaybackStep =
    playbackIdx !== null && previewSteps[playbackIdx] ? previewSteps[playbackIdx] : null;
  const subTrace = ((activeRun?.substitution_json as Record<string, unknown>)?.trace as Array<Record<string, unknown>>) || [];
  const extSteps = ((activeRun?.extraction_json as Record<string, unknown>)?.steps as Array<Record<string, unknown>>) || [];
  const compLayers = ((activeRun?.composition_json as Record<string, unknown>)?.layers as Record<string, unknown>) || null;

  const chapterKeys = keys.filter((k) => k.key_kind === "CHAPTER_KEY");
  const submatrixKeys = keys.filter((k) => k.key_kind === "SUBMATRIX_KEY");

  return (
    <div className="flex flex-col gap-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-main-heading">Decoding Configuration & Path Visualizer</h1>
          <p className="text-secondary-ui mt-1">
            Source-grounded position intelligence, Chapter/Submatrix key validation, backend-authoritative
            traversal visualization, Stage 2 symbolic substitution, and byte-for-byte reproduction.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" onClick={() => setShowSpecs((s) => !s)} className="btn-secondary btn-compact">
            <BookOpen className="w-3.5 h-3.5" />
            {showSpecs ? "Hide Specifications" : "Formal Bandha Specs"}
          </button>
          <button type="button" onClick={loadBase} className="btn-secondary btn-compact">
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>
          <button type="button" onClick={handlePreview} className="btn-secondary btn-compact" disabled={!selectedBandhaVersionId}>
            <Compass className="w-3.5 h-3.5" />
            Preview Path
          </button>
          <button type="button" onClick={handleExecuteDecode} className="btn-accent btn-compact" disabled={!selectedBandhaVersionId}>
            <Play className="w-3.5 h-3.5" />
            Execute Decode Run
          </button>
        </div>
      </div>

      {notice && (
        <div className="panel-compact bg-[var(--brand-surface-light)] border-[var(--brand-border)] text-[var(--brand-text-deep)] text-[13px]">
          {notice}
        </div>
      )}

      {/* Formal Bandha Specification Drawer */}
      {showSpecs && (
        <section className="panel-surface flex flex-col gap-3">
          <h2 className="text-section-heading">Formal Decoding Specifications (Source-Grounded Audit)</h2>
          <p className="text-metadata">
            Only methods whose rules are explicitly established in a cited source with worked examples become
            available as DOCUMENTED_HISTORICAL plugins. Synthetic software-testing plugins are strictly excluded
            from historical selection.
          </p>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {specs.map((sp) => (
              <div key={String(sp.method_id)} className="p-3 rounded-[8px] bg-[var(--bg-page)] border border-[var(--border-neutral)] flex flex-col gap-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-[13px]">{String(sp.name)}</span>
                  <StatusBadge status={String(sp.rule_status)} compact />
                </div>
                <div className="text-[11px] text-[var(--text-secondary)]">
                  Unresolved rule fields: <strong>{Array.isArray(sp.unresolved_fields) ? sp.unresolved_fields.length : 0}</strong>
                </div>
                <ul className="text-[11px] text-[var(--accent-hover)] list-disc pl-4 space-y-0.5">
                  {((sp.missing_information as string[]) || []).map((m, i) => (
                    <li key={i}>{m}</li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Configuration Grid */}
      <div className="panel-compact flex flex-col gap-3">
        <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-6 gap-2.5">
          <div>
            <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">1. Source Document</label>
            <select className="input-standard text-[12px]" value={selectedArtifactId} onChange={(e) => setSelectedArtifactId(e.target.value)}>
              <option value="">All Documents</option>
              {artifacts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.filename}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">2. Cakra / Matrix</label>
            <select className="input-standard text-[12px] font-mono-tech" value={selectedMatrixId} onChange={(e) => setSelectedMatrixId(e.target.value)}>
              {matrices.length === 0 && <option value="">No matrices available</option>}
              {matrices.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.matrix_type} ({m.rows}×{m.columns})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">3. Matrix Version</label>
            <select className="input-standard text-[12px] font-mono-tech" value={selectedVersionId} onChange={(e) => setSelectedVersionId(e.target.value)}>
              {versions.map((v) => (
                <option key={v.id} value={v.id}>
                  v{v.version_number} {v.approved_at ? "(Approved)" : "(Draft)"}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">4. Selection Extent</label>
            <select className="input-standard text-[12px]" value={selectionKind} onChange={(e) => setSelectionKind(e.target.value as SelectionKind)}>
              <option value="SINGLE_CELL">Single Cell</option>
              <option value="ROW">Entire Row</option>
              <option value="COLUMN">Entire Column</option>
              <option value="SUBMATRIX">Submatrix (9×9 Navamanka)</option>
              <option value="REGION">Rectangular Region</option>
              <option value="FULL_CAKRA">Entire Cakra</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">5. Bandha (Documented)</label>
            <select className="input-standard text-[12px] font-mono-tech" value={selectedBandhaVersionId} onChange={(e) => setSelectedBandhaVersionId(e.target.value)}>
              {bandhas.length === 0 ? (
                <option value="">No established historical Bandha yet (enable dev fixtures below to test)</option>
              ) : (
                bandhas.flatMap((b) =>
                  ((b.versions as Array<Record<string, unknown>>) || []).map((v) => (
                    <option key={String(v.id)} value={String(v.id)}>
                      {String(b.canonical_name)} v{String(v.version)} [{String(v.category || v.review_status)}]
                    </option>
                  ))
                )
              )}
            </select>
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">6. Mapping Source</label>
            <select className="input-standard text-[12px]" value={mappingMode} onChange={(e) => setMappingMode(e.target.value as "NONE" | "STAGE2_KNOWLEDGE" | "MAPPING_SET")}>
              <option value="STAGE2_KNOWLEDGE">Stage 2 Approved Symbolic Knowledge</option>
              <option value="MAPPING_SET">Stage 3 Mapping Version</option>
              <option value="NONE">Extraction Only (No Mapping)</option>
            </select>
          </div>
        </div>

        {/* Keys, Mapping/Composition Version & Extent Parameters */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-2.5 pt-2 border-t border-[var(--border-neutral)] items-end">
          <div>
            <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">Chapter Key (if required)</label>
            <select className="input-standard text-[12px]" value={chapterKeyId} onChange={(e) => setChapterKeyId(e.target.value)}>
              <option value="">None (no silent default)</option>
              {chapterKeys.map((k) => (
                <option key={String(k.id)} value={String(k.id)}>
                  {String(k.key_name)}={String(k.key_value)} [{String(k.review_status)}]
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">Submatrix Key (if required)</label>
            <select className="input-standard text-[12px]" value={submatrixKeyId} onChange={(e) => setSubmatrixKeyId(e.target.value)}>
              <option value="">None (no silent default)</option>
              {submatrixKeys.map((k) => (
                <option key={String(k.id)} value={String(k.id)}>
                  {String(k.key_name)}={String(k.key_value)} [{String(k.review_status)}]
                </option>
              ))}
            </select>
          </div>
          {mappingMode === "MAPPING_SET" ? (
            <div>
              <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">Mapping Version</label>
              <select className="input-standard text-[12px] font-mono-tech" value={selectedMappingVersionId} onChange={(e) => setSelectedMappingVersionId(e.target.value)}>
                <option value="">Select MappingVersion…</option>
                {mappings.flatMap((m) =>
                  ((m.versions as Array<Record<string, unknown>>) || []).map((v) => (
                    <option key={String(v.id)} value={String(v.id)}>
                      {String(m.name)} v{String(v.version)} [{String(v.review_status)}]
                    </option>
                  ))
                )}
              </select>
            </div>
          ) : (
            <div>
              <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">Bandha Params (JSON)</label>
              <input className="input-standard text-[12px] font-mono-tech" value={bandhaParamsText} onChange={(e) => setBandhaParamsText(e.target.value)} />
            </div>
          )}
          <div>
            <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">Composition Rule Version</label>
            <select className="input-standard text-[12px]" value={selectedCompRuleVersionId} onChange={(e) => setSelectedCompRuleVersionId(e.target.value)}>
              <option value="">Uncomposed Phonetic/Symbol Layers Only</option>
              {compRuleSets.flatMap((cs) =>
                ((cs.versions as Array<Record<string, unknown>>) || []).map((v) => (
                  <option key={String(v.id)} value={String(v.id)}>
                    {String(cs.name)} v{String(v.version)}
                  </option>
                ))
              )}
            </select>
          </div>
          {selectionKind === "SUBMATRIX" ? (
            <div>
              <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">Navamanka Submatrix (1–9)</label>
              <input className="input-standard text-[12px] font-mono-tech" type="number" min={1} max={9} value={submatrixIdx} onChange={(e) => setSubmatrixIdx(Number(e.target.value))} />
            </div>
          ) : selectionKind === "REGION" ? (
            <div className="grid grid-cols-2 gap-1.5">
              <input className="input-standard text-[12px] font-mono-tech" type="number" min={startCoord[0]} placeholder="End R" value={endCoord[0]} onChange={(e) => setEndCoord([Number(e.target.value), endCoord[1]])} />
              <input className="input-standard text-[12px] font-mono-tech" type="number" min={startCoord[1]} placeholder="End C" value={endCoord[1]} onChange={(e) => setEndCoord([endCoord[0], Number(e.target.value)])} />
            </div>
          ) : (
            <label className="flex items-center gap-2 text-[11px] text-[var(--text-secondary)] pb-2">
              <input type="checkbox" checked={showTestFixtures} onChange={(e) => setShowTestFixtures(e.target.checked)} />
              Show Synthetic Software-Test Fixtures (Non-Historical)
            </label>
          )}
        </div>
      </div>

      {/* Main Matrix Path Visualizer + Position Intelligence */}
      <div className="grid grid-cols-1 xl:grid-cols-[1fr_380px] gap-4 items-start">
        <div className="panel-surface p-0 overflow-hidden">
          <div className="px-4 py-2.5 bg-[var(--bg-surface-secondary)] border-b border-[var(--border-neutral)] flex flex-wrap items-center justify-between gap-2 text-[12px] font-mono-tech">
            <span>
              1-Based Start: R{startCoord[0]}, C{startCoord[1]} · Backend Steps: {previewPath.length}
              {activePlaybackStep
                ? ` · Step #${String(activePlaybackStep.step_index)} (${String(
                    activePlaybackStep.direction_from_prev || "MOVE"
                  )})`
                : ""}
            </span>
            {previewPath.length > 0 && (
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => {
                    setIsPlaying(false);
                    setPlaybackIdx((i) => (i === null ? 0 : Math.max(0, i - 1)));
                  }}
                  className="btn-secondary btn-compact !px-2"
                  title="Previous step"
                >
                  <SkipBack className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    if (playbackIdx === null || playbackIdx >= previewPath.length - 1) setPlaybackIdx(0);
                    setIsPlaying((p) => !p);
                  }}
                  className="btn-secondary btn-compact !px-2"
                  title="Animate backend path"
                >
                  {isPlaying ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setIsPlaying(false);
                    setPlaybackIdx((i) => (i === null ? 0 : Math.min(previewPath.length - 1, i + 1)));
                  }}
                  className="btn-secondary btn-compact !px-2"
                  title="Next step"
                >
                  <SkipForward className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setIsPlaying(false);
                    setPlaybackIdx(null);
                  }}
                  className="btn-secondary btn-compact"
                >
                  Show All
                </button>
              </div>
            )}
          </div>

          {!activeMatrix ? (
            <div className="p-8 text-secondary-ui">
              Upload and digitize a matrix in Stage 1 to explore positions and execute deterministic traversals here.
            </div>
          ) : (
            <div className="overflow-auto p-4 bg-[var(--bg-page)] max-h-[540px]">
              <svg
                width={HDR_SZ + activeMatrix.columns * CELL_SZ + 8}
                height={HDR_SZ + activeMatrix.rows * CELL_SZ + 8}
                className="block"
              >
                {Array.from({ length: activeMatrix.columns }, (_, c) => (
                  <text key={`c-${c}`} x={HDR_SZ + c * CELL_SZ + CELL_SZ / 2} y={16} textAnchor="middle" fontSize={10} fill="#747581" fontFamily="monospace">
                    {c + 1}
                  </text>
                ))}
                {Array.from({ length: activeMatrix.rows }, (_, r) => (
                  <text key={`r-${r}`} x={12} y={HDR_SZ + r * CELL_SZ + CELL_SZ / 2 + 4} textAnchor="middle" fontSize={10} fill="#747581" fontFamily="monospace">
                    {r + 1}
                  </text>
                ))}
                {Array.from({ length: activeMatrix.rows }, (_, rIdx) =>
                  Array.from({ length: activeMatrix.columns }, (_, cIdx) => {
                    const r = rIdx + 1;
                    const c = cIdx + 1;
                    const cell = cellMap.get(`${r}:${c}`);
                    const isStart = startCoord[0] === r && startCoord[1] === c;
                    const isUnresolved = !cell || !cell.accepted_value || !["ACCEPTED", "CORRECTED"].includes(cell.review_status);
                    const isPlaybackCur =
                      activePlaybackStep &&
                      Number(activePlaybackStep.row) === r &&
                      Number(activePlaybackStep.col) === c;
                    const isTraceSel =
                      selectedTraceStep &&
                      Number(selectedTraceStep.row) === r &&
                      Number(selectedTraceStep.col) === c;
                    const x = HDR_SZ + cIdx * CELL_SZ;
                    const y = HDR_SZ + rIdx * CELL_SZ;
                    const val = cell?.accepted_value ?? cell?.raw_ocr ?? "";
                    return (
                      <g key={`${r}-${c}`} onClick={() => handleSelectCell(r, c)} style={{ cursor: "pointer" }}>
                        <rect
                          x={x}
                          y={y}
                          width={CELL_SZ}
                          height={CELL_SZ}
                          fill={
                            isPlaybackCur || isTraceSel
                              ? "#F6E9DF"
                              : isStart
                                ? "#E9EAF3"
                                : isUnresolved
                                  ? "#FFFDF6"
                                  : "#FFFFFF"
                          }
                          stroke={isPlaybackCur || isTraceSel ? "#B96835" : isStart ? "#454A80" : "#E5E3DC"}
                          strokeWidth={isStart || isTraceSel || isPlaybackCur ? 2 : 1}
                        />
                        <text x={x + CELL_SZ / 2} y={y + CELL_SZ / 2 + 4} textAnchor="middle" fontSize={11} fontFamily="monospace" fill="#252735">
                          {val.slice(0, 3)}
                        </text>
                      </g>
                    );
                  })
                )}
                {/* Alternative Run Path (if comparing) */}
                {compareAltPath.length > 1 && (
                  <polyline
                    fill="none"
                    stroke="#62699C"
                    strokeWidth={1.5}
                    strokeDasharray="4 3"
                    strokeOpacity={0.7}
                    points={compareAltPath
                      .map(([r, c]) => `${HDR_SZ + (c - 1) * CELL_SZ + CELL_SZ / 2},${HDR_SZ + (r - 1) * CELL_SZ + CELL_SZ / 2}`)
                      .join(" ")}
                  />
                )}
                {/* Authoritative Backend Traversal Path Overlay */}
                {visiblePath.length > 1 && (
                  <polyline
                    fill="none"
                    stroke="#B96835"
                    strokeWidth={2}
                    strokeOpacity={0.8}
                    points={visiblePath
                      .map(([r, c]) => `${HDR_SZ + (c - 1) * CELL_SZ + CELL_SZ / 2},${HDR_SZ + (r - 1) * CELL_SZ + CELL_SZ / 2}`)
                      .join(" ")}
                  />
                )}
                {visiblePath.map(([r, c], idx) => (
                  <text
                    key={`step-${idx}`}
                    x={HDR_SZ + (c - 1) * CELL_SZ + 3}
                    y={HDR_SZ + (r - 1) * CELL_SZ + 10}
                    fontSize={8}
                    fontWeight={700}
                    fill="#9D542B"
                    fontFamily="monospace"
                  >
                    {idx + 1}
                  </text>
                ))}
              </svg>
            </div>
          )}
        </div>

        {/* Right Column: Position Intelligence + Key Creator + Active Run */}
        <div className="flex flex-col gap-4">
          <div className="panel-compact flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <h2 className="text-subheading">Position Intelligence</h2>
              <span className="text-metadata font-mono-tech">R{startCoord[0]} C{startCoord[1]}</span>
            </div>
            {insights ? (
              <div className="text-[12px] font-mono-tech space-y-1 text-[var(--text-secondary)]">
                <div>
                  Accepted:{" "}
                  <strong className="text-[var(--text-primary)]">
                    {String((insights.identity as Record<string, unknown>)?.accepted_value ?? "unapproved")}
                  </strong>{" "}
                  · Status: {String((insights.identity as Record<string, unknown>)?.cell_review_status)}
                </div>
                <div>Raw OCR: {String((insights.identity as Record<string, unknown>)?.raw_ocr ?? "none")}</div>
                <div>
                  Submatrix:{" "}
                  {(insights.geometry as Record<string, unknown>)?.submatrix
                    ? `#${String(((insights.geometry as Record<string, unknown>).submatrix as Record<string, unknown>).submatrix_index)}`
                    : "n/a"}{" "}
                  · Center Dist: {String((insights.geometry as Record<string, unknown>)?.distance_from_center)}
                </div>
                <div>
                  Repeated neighbor values:{" "}
                  {Object.keys(((insights.neighborhood as Record<string, unknown>)?.repeated_values as Record<string, unknown>) || {}).length}
                  {" · "}Unreviewed neighbors:{" "}
                  {String((insights.neighborhood as Record<string, unknown>)?.unreviewed_cells)}
                </div>
                {(insights.identity as Record<string, unknown>)?.crop_url ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={`http://localhost:8000${String((insights.identity as Record<string, unknown>).crop_url)}`}
                    alt="Selected cell original crop"
                    className="h-[56px] w-full object-contain bg-white rounded border border-[var(--border-neutral)] mt-1"
                  />
                ) : null}
              </div>
            ) : (
              <p className="text-secondary-ui">
                Click any cell in the matrix to inspect coordinates, neighbors, Stage 2 symbolic links, and preserved crop.
              </p>
            )}
          </div>

          {/* Register First-Class Chapter / Submatrix Key */}
          <form onSubmit={handleCreateKey} className="panel-compact flex flex-col gap-2">
            <div className="text-[12px] font-semibold flex items-center gap-1.5">
              <KeyRound className="w-3.5 h-3.5 text-[var(--brand-primary)]" />
              Register Chapter / Submatrix Key
            </div>
            <div className="grid grid-cols-3 gap-1.5">
              <select className="input-standard text-[11px]" value={newKeyKind} onChange={(e) => setNewKeyKind(e.target.value as "CHAPTER_KEY" | "SUBMATRIX_KEY")}>
                <option value="CHAPTER_KEY">CHAPTER</option>
                <option value="SUBMATRIX_KEY">SUBMATRIX</option>
              </select>
              <input className="input-standard text-[11px]" placeholder="Key name" value={newKeyName} onChange={(e) => setNewKeyName(e.target.value)} required />
              <input className="input-standard text-[11px]" placeholder="Value (1..9)" value={newKeyValue} onChange={(e) => setNewKeyValue(e.target.value)} required />
            </div>
            <button type="submit" className="btn-secondary btn-compact w-full">
              Save Key as DRAFT
            </button>
          </form>

          {activeRun && (
            <div className="panel-compact flex flex-col gap-2">
              <div className="flex items-center justify-between">
                <h2 className="text-subheading">Active Decode Run</h2>
                <StatusBadge status={String(activeRun.output_status)} compact />
              </div>
              <div className="text-[11px] font-mono-tech text-[var(--text-secondary)]">
                Decision: {String(activeRun.decision)}
                <br />
                Mapping: {String(activeRun.mapping_source || "NONE")}
                <br />
                Hash: {String(activeRun.integrity_hash).slice(0, 16)}…
              </div>
              <button type="button" onClick={handleReproduce} className="btn-secondary btn-compact w-full">
                <ShieldCheck className="w-3.5 h-3.5" />
                Verify Deterministic Reproducibility
              </button>
              {reproResult && (
                <div className="p-2 rounded-[6px] bg-[var(--brand-surface-light)] text-[11px] font-mono-tech text-[var(--brand-text-deep)]">
                  Reproducible: <strong>{String(reproResult.reproducible)}</strong>
                </div>
              )}
              {recentRuns.length > 1 && (
                <div className="flex gap-1.5 pt-1 border-t border-[var(--border-neutral)]">
                  <select className="input-standard text-[11px] flex-1" value={compareRunBId} onChange={(e) => setCompareRunBId(e.target.value)}>
                    <option value="">Compare with another run…</option>
                    {recentRuns
                      .filter((r) => String(r.id) !== String(activeRun.id))
                      .map((r) => (
                        <option key={String(r.id)} value={String(r.id)}>
                          {String(r.id).slice(0, 8)} · {String(r.output_status)}
                        </option>
                      ))}
                  </select>
                  <button type="button" onClick={handleCompareRuns} className="btn-secondary btn-compact" disabled={!compareRunBId}>
                    Diff
                  </button>
                </div>
              )}
              {compareResult && (
                <div className="p-2 rounded bg-[var(--bg-page)] border border-[var(--border-neutral)] text-[11px] font-mono-tech">
                  Diff: {JSON.stringify(compareResult.differences)}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Layered Output & Click-to-Origin Inspection */}
      {activeRun && (
        <section className="panel-surface flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-section-heading">Traceable Layered Sequence (Click any step to inspect origin)</h2>
            {compLayers && (
              <span className="text-metadata font-mono-tech">
                Word segmentation: {String(compLayers.word_segmentation_status)}
              </span>
            )}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {(subTrace.length > 0 ? subTrace : extSteps).map((step, idx) => {
              const label = String(step.output_symbol ?? step.phonetic_value ?? step.extracted_value ?? "∅");
              const isSel = selectedTraceStep?.step_index === step.step_index;
              return (
                <button
                  key={idx}
                  type="button"
                  onClick={() => setSelectedTraceStep(step)}
                  className={`px-2.5 py-1.5 rounded-[6px] border font-mono-tech text-[12px] ${
                    isSel
                      ? "bg-[var(--accent-primary)] text-white border-[var(--accent-primary)]"
                      : "bg-[var(--bg-page)] border-[var(--border-neutral)] hover:border-[var(--brand-primary)]"
                  }`}
                >
                  <span className="text-[10px] opacity-70 mr-1">#{String(step.step_index)}</span>
                  {label}
                </button>
              );
            })}
          </div>
          {selectedTraceStep && (
            <pre className="p-3 rounded-[8px] bg-[var(--bg-page)] border border-[var(--border-neutral)] text-[11px] font-mono-tech overflow-auto">
              {JSON.stringify(selectedTraceStep, null, 2)}
            </pre>
          )}
        </section>
      )}

      {/* Recent Runs History */}
      {recentRuns.length > 0 && (
        <section className="panel-surface flex flex-col gap-3">
          <h2 className="text-section-heading flex items-center gap-2">
            <GitCompare className="w-4 h-4 text-[var(--brand-primary)]" />
            Persisted Decode Runs ({recentRuns.length})
          </h2>
          <div className="divide-y divide-[var(--border-neutral)] text-[12px] font-mono-tech">
            {recentRuns.slice(0, 12).map((r) => (
              <div
                key={String(r.id)}
                onClick={() => {
                  setActiveRun(r);
                  setPreviewPath(((r.traversal_json as Record<string, unknown>)?.coordinates as number[][]) || []);
                  setPreviewSteps(((r.extraction_json as Record<string, unknown>)?.steps as Array<Record<string, unknown>>) || []);
                }}
                className="py-2.5 flex flex-wrap items-center justify-between gap-2 cursor-pointer hover:bg-[var(--bg-page)] px-2 rounded-[6px]"
              >
                <span>
                  Run {String(r.id).slice(0, 8)} · Mapping: {String(r.mapping_source || "NONE")} · Hash{" "}
                  {String(r.integrity_hash).slice(0, 12)}…
                </span>
                <StatusBadge status={String(r.output_status)} compact />
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
