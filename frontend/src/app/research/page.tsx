"use client";

import React, { useEffect, useState } from "react";
import {
  ShieldCheck,
  Play,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  FileText,
  Scale,
  RefreshCw,
} from "lucide-react";
import { stage4Api } from "@/lib/stage4Api";
import { stage5Api } from "@/lib/stage5Api";
import { decodeApi } from "@/lib/decodeApi";

export default function ResearchWorkspacePage() {
  const [workflows, setWorkflows] = useState<Array<Record<string, unknown>>>([]);
  const [refDocs, setRefDocs] = useState<Array<Record<string, unknown>>>([]);
  const [exemplars, setExemplars] = useState<Array<Record<string, unknown>>>([]);
  const [decodeRuns, setDecodeRuns] = useState<Array<Record<string, unknown>>>([]);

  // Launch form state
  const [question, setQuestion] = useState<string>(
    "Investigate whether the selected PDF matrix exemplar and deterministic decode sequence correspond to any reviewed verse in the supplied Adhyaya 1 Kannada poem corpus."
  );
  const [selectedRefDocId, setSelectedRefDocId] = useState<string>("");
  const [selectedExemplarId, setSelectedExemplarId] = useState<string>("");
  const [selectedDecodeRunId, setSelectedDecodeRunId] = useState<string>("");
  const [candidateOverride, setCandidateOverride] = useState<string>("");
  const [running, setRunning] = useState<boolean>(false);

  // Selected workflow details
  const [selectedWfId, setSelectedWfId] = useState<string>("");
  const [wfDetail, setWfDetail] = useState<Record<string, unknown> | null>(null);
  const [evidenceData, setEvidenceData] = useState<Record<string, unknown> | null>(null);
  const [hypItems, setHypItems] = useState<Array<Record<string, unknown>>>([]);
  const [reportData, setReportData] = useState<Record<string, unknown> | null>(null);
  const [tab, setTab] = useState<"workspace" | "hypotheses" | "verification" | "report">("workspace");

  // Human decision form
  const [decChoice, setDecChoice] = useState<string>("ABSTAINED");
  const [decHypId, setDecHypId] = useState<string>("");
  const [decExplanation, setDecExplanation] = useState<string>("");
  const [decMsg, setDecMsg] = useState<string | null>(null);

  // Selected symbol trace highlight
  const [selectedSymbolStep, setSelectedSymbolStep] = useState<Record<string, unknown> | null>(null);
  const [openedVerseId, setOpenedVerseId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadInitial() {
    setError(null);
    try {
      const [wfRes, rdRes, drRes] = await Promise.all([
        stage4Api.listWorkflows(),
        stage4Api.listReferenceDocuments(),
        decodeApi.listDecodeRuns().catch(() => ({ items: [], total: 0 })),
      ]);
      setWorkflows(wfRes.items);
      setRefDocs(rdRes.items);
      setDecodeRuns(drRes.items);
      const firstDoc = String(rdRes.items[0]?.id || "");
      if (firstDoc) {
        setSelectedRefDocId(firstDoc);
        const exRes = await stage4Api.listMatrixExemplars(firstDoc);
        setExemplars(exRes.items);
        if (exRes.items[0]?.id) setSelectedExemplarId(String(exRes.items[0].id));
      }
      if (wfRes.items[0]?.id && !selectedWfId) {
        await loadWorkflow(String(wfRes.items[0].id));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to initialize research workspace.");
    }
  }

  async function loadWorkflow(wfId: string) {
    setSelectedWfId(wfId);
    setDecMsg(null);
    const [wf, ev, hyps, rep] = await Promise.all([
      stage4Api.getWorkflow(wfId),
      stage4Api.getWorkflowEvidence(wfId),
      stage4Api.getWorkflowHypotheses(wfId),
      stage4Api.getWorkflowReport(wfId).catch(() => null),
    ]);
    setWfDetail(wf);
    setEvidenceData(ev);
    setHypItems(hyps.items);
    setReportData(rep ? (rep.item as Record<string, unknown>) : null);
    if (hyps.items[0]) {
      const h = hyps.items[0].hypothesis as Record<string, unknown>;
      setDecHypId(String(h?.id || ""));
    }
  }

  async function handleLaunchWorkflow(e: React.FormEvent) {
    e.preventDefault();
    setRunning(true);
    setError(null);
    try {
      const res = await stage4Api.createWorkflow({
        research_question: question,
        reference_document_id: selectedRefDocId || undefined,
        matrix_exemplar_id: selectedExemplarId || undefined,
        decode_run_id: selectedDecodeRunId || undefined,
        candidate_query_override: candidateOverride.trim() || undefined,
      });
      const newId = String(res.item.id);
      await loadInitial();
      await loadWorkflow(newId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Workflow execution failed.");
    } finally {
      setRunning(false);
    }
  }

  async function handleRecordDecision(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedWfId) return;
    setDecMsg(null);
    try {
      const res = await stage4Api.recordDecision(selectedWfId, {
        decision: decChoice,
        decided_by: "researcher",
        explanation: decExplanation,
        hypothesis_id: decHypId || undefined,
      });
      const rep = res.report as Record<string, unknown>;
      setDecMsg(`Decision recorded. Immutable Report v${String(rep?.version_number)} published.`);
      setDecExplanation("");
      await loadWorkflow(selectedWfId);
    } catch (err) {
      setDecMsg(err instanceof Error ? err.message : "Failed to record decision.");
    }
  }

  useEffect(() => {
    loadInitial();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const wfItem = (wfDetail?.item || null) as Record<string, unknown> | null;
  const evItems = ((evidenceData?.items || []) as Array<Record<string, unknown>>);
  const latestPack = (evidenceData?.latest_pack || null) as Record<string, unknown> | null;
  const reportSections = ((reportData?.sections_json || {}) as Record<string, unknown>);
  const mappingTracePreview = ((
    (reportSections["11_mapping_version_and_trace"] as Record<string, unknown> | null)?.trace_preview || []
  ) as Array<Record<string, unknown>>);

  return (
    <div className="space-y-[28px]">
      <div>
        <h1 className="text-[26px] font-semibold text-[var(--text-primary)] tracking-tight">
          Matrix-to-Poem Research, Hypothesis Comparison & Adversarial Verification
        </h1>
        <p className="text-[14px] text-[var(--text-secondary)] mt-1">
          Execute bounded specialist research workflows connecting the 69-page PDF, Stage 3 deterministic decodes,
          supplied Kannada verses, and Stage 2 historical evidence. Hard constraints are never overridden by soft scores.
        </p>
      </div>

      {error && (
        <div className="p-4 rounded-[8px] bg-[var(--accent-surface-light)] border border-[var(--accent-border)] text-[13px] flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-[var(--accent-primary)] shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Launch New Bounded Research Workflow */}
      <form
        onSubmit={handleLaunchWorkflow}
        className="p-[20px] rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] space-y-4"
      >
        <div className="text-[15px] font-semibold flex items-center gap-2">
          <Play className="w-4 h-4 text-[var(--brand-primary)]" />
          Launch Bounded Stage 4 Research Workflow
        </div>
        <div>
          <label className="block text-[12px] text-[var(--text-secondary)] mb-1">Research Question</label>
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            required
            className="w-full h-[40px] px-3 rounded-[8px] border border-[var(--border-neutral)] text-[14px] bg-[var(--bg-surface)]"
          />
        </div>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <div>
            <label className="block text-[11px] text-[var(--text-secondary)] mb-1">Reference PDF</label>
            <select
              value={selectedRefDocId}
              onChange={(e) => setSelectedRefDocId(e.target.value)}
              className="w-full h-[36px] px-2 rounded-[6px] border border-[var(--border-neutral)] text-[12px] bg-[var(--bg-surface)]"
            >
              <option value="">None</option>
              {refDocs.map((d) => (
                <option key={String(d.id)} value={String(d.id)}>
                  {String(d.filename)} ({String(d.page_count)}p)
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-[var(--text-secondary)] mb-1">Matrix Exemplar</label>
            <select
              value={selectedExemplarId}
              onChange={(e) => setSelectedExemplarId(e.target.value)}
              className="w-full h-[36px] px-2 rounded-[6px] border border-[var(--border-neutral)] text-[12px] bg-[var(--bg-surface)]"
            >
              <option value="">None</option>
              {exemplars.map((ex) => (
                <option key={String(ex.id)} value={String(ex.id)}>
                  PDF p.{String(ex.pdf_page_index)} · {String(ex.layout_classification)}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-[var(--text-secondary)] mb-1">Stage 3 Decode Run (optional)</label>
            <select
              value={selectedDecodeRunId}
              onChange={(e) => setSelectedDecodeRunId(e.target.value)}
              className="w-full h-[36px] px-2 rounded-[6px] border border-[var(--border-neutral)] text-[12px] bg-[var(--bg-surface)]"
            >
              <option value="">None (test abstention / missing decode)</option>
              {decodeRuns.map((dr) => (
                <option key={String(dr.id)} value={String(dr.id)}>
                  {String(dr.id).slice(0, 8)} · {String(dr.output_status)}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-[var(--text-secondary)] mb-1">Candidate Sequence Query (optional)</label>
            <input
              type="text"
              value={candidateOverride}
              onChange={(e) => setCandidateOverride(e.target.value)}
              placeholder="Kannada or numeric sequence..."
              className="w-full h-[36px] px-2.5 rounded-[6px] border border-[var(--border-neutral)] text-[13px] bg-[var(--bg-surface)]"
            />
          </div>
        </div>
        <button
          type="submit"
          disabled={running}
          className="h-[40px] px-4 rounded-[8px] bg-[var(--accent-primary)] hover:bg-[var(--accent-hover)] text-white text-[14px] font-medium disabled:opacity-50"
        >
          {running ? "Executing Bounded Agents & Adversarial Verifier..." : "Run Research Workflow"}
        </button>
      </form>

      {/* Workflows Split Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-3 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] max-h-[760px] overflow-y-auto divide-y divide-[var(--border-neutral)]">
          <div className="p-[14px] text-[13px] font-semibold">Research Workflows ({workflows.length})</div>
          {workflows.length === 0 ? (
            <div className="p-4 text-[12px] text-[var(--text-secondary)]">No workflows executed yet.</div>
          ) : (
            workflows.map((w) => (
              <button
                key={String(w.id)}
                type="button"
                onClick={() => loadWorkflow(String(w.id))}
                className={`w-full text-left p-3 space-y-1 ${
                  selectedWfId === w.id ? "bg-[var(--brand-surface-light)]" : "hover:bg-[var(--bg-surface-secondary)]"
                }`}
              >
                <div className="text-[12px] font-semibold line-clamp-2">{String(w.research_question)}</div>
                <div className="text-[10px] font-mono-tech text-[var(--brand-text-deep)]">
                  State: {String(w.state)}
                </div>
              </button>
            ))
          )}
        </div>

        <div className="lg:col-span-9 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-[20px] space-y-4">
          {wfItem ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-neutral)] pb-3">
                <div>
                  <div className="text-[16px] font-semibold">{String(wfItem.research_question)}</div>
                  <div className="text-[11px] font-mono-tech text-[var(--text-secondary)] mt-0.5">
                    ID: {String(wfItem.id)} · State: {String(wfItem.state)} · Budget Used:{" "}
                    {JSON.stringify(wfItem.budget_usage_json || {})}
                  </div>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {(
                    [
                      ["workspace", "Workspace & Evidence"],
                      ["hypotheses", `Hypotheses (${hypItems.length})`],
                      ["verification", "Adversarial Verify & Decide"],
                      ["report", "27-Section Report"],
                    ] as const
                  ).map(([k, label]) => (
                    <button
                      key={k}
                      type="button"
                      onClick={() => setTab(k)}
                      className={`h-[32px] px-3 rounded-[6px] text-[12px] font-medium border ${
                        tab === k
                          ? "bg-[var(--brand-primary)] text-white border-[var(--brand-primary)]"
                          : "bg-[var(--bg-surface)] text-[var(--text-secondary)] border-[var(--border-neutral)]"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              {tab === "workspace" && (
                <div className="space-y-4">
                  {/* Decoded Symbol-to-Source-Cell Trace */}
                  {mappingTracePreview.length > 0 && (
                    <div className="p-3 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] space-y-2">
                      <div className="text-[13px] font-semibold">
                        Decoded Symbol Sequence (Click any symbol to highlight source matrix cell)
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {mappingTracePreview.map((st, i) => (
                          <button
                            key={i}
                            type="button"
                            onClick={() => setSelectedSymbolStep(st)}
                            className="px-2 py-1 rounded text-[12px] font-mono-tech bg-[var(--bg-surface)] border border-[var(--brand-border)] hover:bg-[var(--brand-surface-light)]"
                          >
                            #{String(st.step_index ?? i + 1)}: {String(st.output_symbol ?? st.input_value ?? "?")}
                          </button>
                        ))}
                      </div>
                      {selectedSymbolStep && (
                        <div className="p-2 rounded bg-[var(--brand-surface-light)] border border-[var(--brand-border)] text-[12px] font-mono-tech">
                          Source Cell Trace → Row {String(selectedSymbolStep.row)}, Col {String(selectedSymbolStep.col)} · Cell ID:{" "}
                          {String(selectedSymbolStep.cell_id)} · Input: {String(selectedSymbolStep.input_value)} · Output:{" "}
                          {String(selectedSymbolStep.output_symbol)}
                        </div>
                      )}
                    </div>
                  )}

                  {/* Evidence Pack */}
                  <div className="space-y-2">
                    <div className="text-[14px] font-semibold">
                      Versioned Evidence Pack ({evItems.length} items)
                      {latestPack ? (
                        <span className="ml-2 text-[11px] font-mono-tech text-[var(--text-secondary)]">
                          Snapshot SHA-256: {String(latestPack.corpus_snapshot_hash).slice(0, 16)}...
                        </span>
                      ) : null}
                    </div>
                    {evItems.length === 0 ? (
                      <div className="text-[13px] text-[var(--text-secondary)]">
                        Zero matching evidence items retrieved. Review negative-search limitations below.
                      </div>
                    ) : (
                      <div className="space-y-2 max-h-[340px] overflow-y-auto">
                        {evItems.map((it) => (
                          <div
                            key={String(it.id)}
                            className="p-3 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] space-y-1"
                          >
                            <div className="flex items-center justify-between gap-2 text-[11px] font-mono-tech">
                              <span className="font-semibold text-[var(--brand-text-deep)]">
                                {String(it.evidence_category)} · {String(it.match_classification || "N/A")}
                              </span>
                              <span>
                                {String(it.source_page_or_folio || "")} · {String(it.source_reliability || "")}
                              </span>
                            </div>
                            <div className="text-[13px]">{String(it.original_text || "")}</div>
                            <div className="text-[11px] text-[var(--text-secondary)]">{String(it.relevance_explanation)}</div>
                            {Boolean(it.poem_verse_id) && (
                              <button
                                type="button"
                                onClick={() => setOpenedVerseId(String(it.poem_verse_id))}
                                className="text-[11px] text-[var(--accent-primary)] underline mt-1"
                              >
                                Inspect Original Poem Verse Image Crop
                              </button>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                    {openedVerseId && (
                      <div className="p-3 rounded-[8px] border border-[var(--accent-border)] bg-[var(--accent-surface-light)] space-y-2">
                        <div className="flex justify-between items-center text-[12px] font-semibold">
                          <span>Original Poem Verse Crop ({openedVerseId})</span>
                          <button type="button" onClick={() => setOpenedVerseId(null)} className="underline">
                            Close
                          </button>
                        </div>
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={stage4Api.poemVerseImageUrl(openedVerseId)}
                          alt="Matched poem verse original crop"
                          className="w-full max-h-[260px] object-contain bg-white rounded"
                        />
                      </div>
                    )}
                    {latestPack && Array.isArray(latestPack.negative_searches_json) && latestPack.negative_searches_json.length > 0 && (
                      <div className="p-3 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] space-y-1">
                        <div className="text-[12px] font-semibold">Negative Search Coverage Limitations</div>
                        {(latestPack.negative_searches_json as Array<Record<string, unknown>>).map((ns, i) => (
                          <div key={i} className="text-[12px] text-[var(--text-secondary)]">
                            · <span className="font-mono-tech">{String(ns.corpus)}</span>: {String(ns.coverage_limitation)}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              )}

              {tab === "hypotheses" && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {hypItems.map((wrap) => {
                    const h = wrap.hypothesis as Record<string, unknown>;
                    const hcs = (wrap.hard_constraints || []) as Array<Record<string, unknown>>;
                    const soft = (h.soft_evidence_scores_json || {}) as Record<string, unknown>;
                    const findings = (wrap.adversarial_findings || []) as Array<Record<string, unknown>>;
                    return (
                      <div
                        key={String(h.id)}
                        className="p-[16px] rounded-[10px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] space-y-3"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <div className="text-[14px] font-semibold flex items-center gap-1.5">
                              <Scale className="w-4 h-4 text-[var(--brand-primary)]" />
                              Candidate #{String(h.rank_order)} · {String(h.candidate_language_variety || "Unresolved")}
                            </div>
                            <div className="text-[11px] font-mono-tech text-[var(--text-secondary)]">
                              Script: {String(h.candidate_script || "?")} · Poem match: {String(h.poem_match_type)} · Status: {String(h.status)}
                            </div>
                          </div>
                          {h.hard_constraints_passed ? (
                            <span className="px-2 py-0.5 text-[11px] rounded bg-[var(--brand-surface-light)] text-[var(--brand-text-deep)] border border-[var(--brand-border)] flex items-center gap-1">
                              <CheckCircle2 className="w-3.5 h-3.5" /> Hard Pass
                            </span>
                          ) : (
                            <span className="px-2 py-0.5 text-[11px] rounded bg-[var(--accent-surface-light)] text-[var(--accent-primary)] border border-[var(--accent-border)] flex items-center gap-1">
                              <XCircle className="w-3.5 h-3.5" /> Hard Fail
                            </span>
                          )}
                        </div>

                        <div className="p-2.5 rounded bg-[var(--bg-surface)] border border-[var(--border-neutral)] text-[13px]">
                          <div className="text-[10px] font-mono-tech uppercase text-[var(--text-secondary)]">Candidate Reading</div>
                          <div className="mt-0.5">{String(h.candidate_text || "(none)")}</div>
                        </div>

                        {/* Hard Constraints kept strictly separate from Soft Evidence */}
                        <div className="space-y-1">
                          <div className="text-[11px] font-semibold uppercase text-[var(--text-secondary)]">
                            Deterministic Hard Constraints ({hcs.filter((c) => Boolean(c.passed)).length}/{hcs.length} passed)
                          </div>
                          {hcs.map((c) => (
                            <div key={String(c.id)} className="text-[11px] font-mono-tech flex items-center gap-1.5">
                              {c.passed ? (
                                <CheckCircle2 className="w-3.5 h-3.5 text-[var(--brand-primary)] shrink-0" />
                              ) : (
                                <XCircle className="w-3.5 h-3.5 text-[var(--accent-primary)] shrink-0" />
                              )}
                              <span className="truncate">{String(c.constraint_code)}</span>
                            </div>
                          ))}
                        </div>

                        <div className="space-y-1">
                          <div className="text-[11px] font-semibold uppercase text-[var(--text-secondary)]">
                            Soft Evidence Dimensions (Uncalibrated, Separate)
                          </div>
                          <div className="grid grid-cols-2 gap-1.5 text-[11px] font-mono-tech">
                            {Object.entries(soft)
                              .filter(([k]) => k !== "calibration_note")
                              .map(([k, v]) => (
                                <div key={k} className="px-2 py-1 rounded bg-[var(--bg-surface)] border border-[var(--border-neutral)]">
                                  {k}: {v === null || v === undefined ? "n/a" : String(v)}
                                </div>
                              ))}
                          </div>
                        </div>

                        <div className="text-[11px] text-[var(--text-secondary)]">
                          <strong>Adversarial findings:</strong> {findings.length} (blocking:{" "}
                          {findings.filter((f) => Boolean(f.blocking)).length})
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}

              {tab === "verification" && (
                <div className="space-y-5">
                  <div className="flex items-center justify-between">
                    <div className="text-[15px] font-semibold flex items-center gap-2">
                      <ShieldCheck className="w-4 h-4 text-[var(--brand-primary)]" />
                      Adversarial Verification Findings
                    </div>
                    <button
                      type="button"
                      onClick={async () => {
                        await stage4Api.verifyWorkflow(selectedWfId);
                        await loadWorkflow(selectedWfId);
                      }}
                      className="h-[32px] px-3 rounded-[6px] border border-[var(--border-neutral)] text-[12px] flex items-center gap-1.5"
                    >
                      <RefreshCw className="w-3.5 h-3.5" /> Re-run Verifier
                    </button>
                  </div>

                  {hypItems.map((wrap) => {
                    const h = wrap.hypothesis as Record<string, unknown>;
                    const vruns = (wrap.verification_runs || []) as Array<Record<string, unknown>>;
                    const vfinds = (wrap.adversarial_findings || []) as Array<Record<string, unknown>>;
                    return (
                      <div
                        key={String(h.id)}
                        className="p-4 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] space-y-2"
                      >
                        <div className="flex items-center justify-between text-[13px] font-semibold">
                          <span>Candidate #{String(h.rank_order)}: {String(h.candidate_language_variety)}</span>
                          <span className="font-mono-tech text-[12px] text-[var(--accent-primary)]">
                            Verdict: {String(vruns[0]?.verdict || "PENDING")}
                          </span>
                        </div>
                        {vfinds.length === 0 ? (
                          <div className="text-[12px] text-[var(--text-secondary)]">No adversarial findings raised.</div>
                        ) : (
                          <div className="space-y-1.5">
                            {vfinds.map((f) => (
                              <div
                                key={String(f.id)}
                                className="p-2.5 rounded bg-[var(--bg-surface)] border border-[var(--border-neutral)] text-[12px]"
                              >
                                <div className="font-mono-tech text-[11px] font-semibold flex items-center gap-2">
                                  <span className={f.blocking ? "text-[var(--accent-primary)]" : "text-[var(--brand-text-deep)]"}>
                                    [{String(f.severity)}] {String(f.category)} {f.blocking ? "(BLOCKING)" : ""}
                                  </span>
                                </div>
                                <div className="mt-0.5">{String(f.description)}</div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}

                  {/* Human Decision Form (Explanation Required) */}
                  <form
                    onSubmit={handleRecordDecision}
                    className="p-4 rounded-[8px] border border-[var(--brand-border)] bg-[var(--brand-surface-light)] space-y-3"
                  >
                    <div className="text-[14px] font-semibold text-[var(--brand-text-deep)]">
                      Record Human Research Decision (Explanation Mandatory · Publishes Immutable Report Version)
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      <div>
                        <label className="block text-[11px] text-[var(--text-secondary)] mb-1">Decision</label>
                        <select
                          value={decChoice}
                          onChange={(e) => setDecChoice(e.target.value)}
                          className="w-full h-[36px] px-2 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px]"
                        >
                          <option value="ABSTAINED">ABSTAINED (Insufficient Evidence)</option>
                          <option value="NEEDS_MORE_EVIDENCE">NEEDS_MORE_EVIDENCE</option>
                          <option value="REJECTED">REJECTED</option>
                          <option value="ACCEPTED">ACCEPTED (Blocked if Hard Constraints Failed)</option>
                        </select>
                      </div>
                      <div>
                        <label className="block text-[11px] text-[var(--text-secondary)] mb-1">Target Hypothesis</label>
                        <select
                          value={decHypId}
                          onChange={(e) => setDecHypId(e.target.value)}
                          className="w-full h-[36px] px-2 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[12px]"
                        >
                          <option value="">Workflow-level decision</option>
                          {hypItems.map((w) => {
                            const h = w.hypothesis as Record<string, unknown>;
                            return (
                              <option key={String(h.id)} value={String(h.id)}>
                                #{String(h.rank_order)} {String(h.candidate_language_variety)} (HardPass={String(h.hard_constraints_passed)})
                              </option>
                            );
                          })}
                        </select>
                      </div>
                    </div>
                    <div>
                      <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                        Scholarly Explanation (Required)
                      </label>
                      <textarea
                        value={decExplanation}
                        onChange={(e) => setDecExplanation(e.target.value)}
                        required
                        minLength={5}
                        rows={2}
                        placeholder="State the exact source evidence, constraint outcome, or missing evidence justifying this decision..."
                        className="w-full p-2.5 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px]"
                      />
                    </div>
                    <div className="flex items-center justify-between gap-3">
                      <button
                        type="submit"
                        className="h-[36px] px-4 rounded-[8px] bg-[var(--brand-primary)] text-white text-[13px] font-medium"
                      >
                        Record Decision & Publish Report
                      </button>
                      {decMsg && <span className="text-[12px] text-[var(--brand-text-deep)]">{decMsg}</span>}
                    </div>
                  </form>
                </div>
              )}

              {tab === "report" && (
                <div className="space-y-3">
                  {reportData ? (
                    <>
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[13px]">
                        <span className="font-semibold flex items-center gap-1.5">
                          <FileText className="w-4 h-4 text-[var(--brand-primary)]" />
                          Immutable Traceable Research Report v{String(reportData.version_number)} (27 Mandatory Sections)
                        </span>
                        <div className="flex items-center gap-2">
                          <a
                            href={stage5Api.reportExportUrl(selectedWfId, "html", Number(reportData.version_number))}
                            target="_blank"
                            rel="noreferrer"
                            className="px-2.5 py-1 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[11px] font-medium hover:bg-[var(--bg-surface-secondary)]"
                          >
                            Export HTML
                          </a>
                          <a
                            href={stage5Api.reportExportUrl(selectedWfId, "pdf", Number(reportData.version_number))}
                            target="_blank"
                            rel="noreferrer"
                            className="px-2.5 py-1 rounded-[6px] border border-[var(--brand-border)] bg-[var(--brand-surface-light)] text-[var(--brand-text-deep)] text-[11px] font-medium"
                          >
                            Export PDF
                          </a>
                          <a
                            href={stage5Api.reportExportUrl(selectedWfId, "json", Number(reportData.version_number))}
                            target="_blank"
                            rel="noreferrer"
                            className="px-2.5 py-1 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[11px] font-mono-tech"
                          >
                            Provenance JSON
                          </a>
                        </div>
                      </div>
                      <div className="font-mono-tech text-[11px] text-[var(--text-secondary)]">
                        SHA-256: {String(reportData.report_hash)}
                      </div>
                      <div className="space-y-2 max-h-[580px] overflow-y-auto pr-1">
                        {Object.entries(reportSections).map(([secKey, secVal]) => (
                          <details
                            key={secKey}
                            open={secKey.startsWith("01_") || secKey.startsWith("24_")}
                            className="p-3 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)]"
                          >
                            <summary className="cursor-pointer text-[12px] font-mono-tech font-semibold text-[var(--brand-text-deep)]">
                              {secKey}
                            </summary>
                            <pre className="mt-2 text-[11px] font-mono-tech overflow-x-auto whitespace-pre-wrap text-[var(--text-primary)]">
                              {typeof secVal === "string" ? secVal : JSON.stringify(secVal, null, 2)}
                            </pre>
                          </details>
                        ))}
                      </div>
                    </>
                  ) : (
                    <div className="text-[13px] text-[var(--text-secondary)]">No report generated yet.</div>
                  )}
                </div>
              )}
            </>
          ) : (
            <div className="p-8 text-center text-[14px] text-[var(--text-secondary)]">
              Launch a research workflow above or select an existing workflow on the left.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
