"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  Eye,
  History,
  Layers,
  RefreshCw,
  ScanLine,
  Sparkles,
} from "lucide-react";
import { knowledgeApi } from "@/lib/knowledgeApi";
import { StatusBadge } from "@/components/StatusBadge";

type MappingStatus =
  | "UNRESOLVED"
  | "OCR_PROPOSED"
  | "HUMAN_REVIEWED"
  | "APPROVED"
  | "REJECTED";

export default function NumberedReference64Page() {
  const [table, setTable] = useState<Record<string, unknown> | null>(null);
  const [entries, setEntries] = useState<Array<Record<string, unknown>>>([]);
  const [statusSummary, setStatusSummary] = useState<Record<string, number>>({});
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<{
    item: Record<string, unknown>;
    version_history: Array<Record<string, unknown>>;
    numeric_mappings: Array<Record<string, unknown>>;
  } | null>(null);

  const [scripts, setScripts] = useState<Array<Record<string, unknown>>>([]);
  const [phoneticUnits, setPhoneticUnits] = useState<Array<Record<string, unknown>>>([]);
  const [mulaVarnas, setMulaVarnas] = useState<Array<Record<string, unknown>>>([]);
  const [graphemes, setGraphemes] = useState<Array<Record<string, unknown>>>([]);

  const [showOverlay, setShowOverlay] = useState(false);
  const [overlayVariant, setOverlayVariant] = useState<"overlay" | "original">("overlay");
  const [cropVariant, setCropVariant] = useState<"glyph" | "enhanced" | "pair">("glyph");
  const [similarMatches, setSimilarMatches] = useState<Array<Record<string, unknown>>>([]);

  // Review form state
  const [humanTranscription, setHumanTranscription] = useState("");
  const [phoneticInterp, setPhoneticInterp] = useState("");
  const [altText, setAltText] = useState("");
  const [scriptId, setScriptId] = useState("");
  const [graphemeId, setGraphemeId] = useState("");
  const [phoneticUnitId, setPhoneticUnitId] = useState("");
  const [mulaVarnaId, setMulaVarnaId] = useState("");
  const [reviewStatus, setReviewStatus] = useState<MappingStatus>("HUMAN_REVIEWED");
  const [reviewNotes, setReviewNotes] = useState("");

  const [loading, setLoading] = useState(true);
  const [digitizing, setDigitizing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const loadEntries = useCallback(async () => {
    setLoading(true);
    try {
      const [res, sc, pu, mv, gr] = await Promise.all([
        knowledgeApi.listReference64Entries({
          mappingStatus: statusFilter || undefined,
        }),
        knowledgeApi.listScripts(),
        knowledgeApi.listPhoneticUnits(),
        knowledgeApi.listMulaVarnas(),
        knowledgeApi.listGraphemes(),
      ]);
      setTable(res.table);
      setEntries(res.items);
      setStatusSummary(res.status_summary || {});
      setScripts(sc.items);
      setPhoneticUnits(pu.items);
      setMulaVarnas(mv.items);
      setGraphemes(gr.items);
      if (!selectedId && res.items.length > 0) {
        setSelectedId(String(res.items[0].id));
      }
    } finally {
      setLoading(false);
    }
  }, [statusFilter, selectedId]);

  useEffect(() => {
    loadEntries();
  }, [loadEntries]);

  const loadDetail = useCallback(async (id: string) => {
    setSimilarMatches([]);
    const res = await knowledgeApi.getReference64Entry(id);
    setDetail(res);
    const it = res.item;
    setHumanTranscription(String(it.human_transcription || ""));
    setPhoneticInterp(String(it.phonetic_interpretation || ""));
    const alts = Array.isArray(it.alternative_interpretations_json)
      ? (it.alternative_interpretations_json as Array<Record<string, unknown>>)
          .map((a) => String(a.reading || a.value || ""))
          .filter(Boolean)
          .join(", ")
      : "";
    setAltText(alts);
    setScriptId(String(it.script_id || ""));
    setGraphemeId(String(it.grapheme_id || ""));
    setPhoneticUnitId(String(it.phonetic_unit_id || ""));
    setMulaVarnaId(String(it.mula_varna_id || ""));
    const curStatus = String(it.mapping_status || "UNRESOLVED") as MappingStatus;
    setReviewStatus(
      curStatus === "OCR_PROPOSED" || curStatus === "UNRESOLVED"
        ? "HUMAN_REVIEWED"
        : curStatus
    );
    setReviewNotes("");
  }, []);

  useEffect(() => {
    if (selectedId) {
      loadDetail(selectedId);
    }
  }, [selectedId, loadDetail]);

  const handleDigitize = async (force = false) => {
    setDigitizing(true);
    setNotice(null);
    try {
      const res = await knowledgeApi.digitizeReference64({
        pdf_page_index: 1,
        force_reprocess: force,
      });
      setNotice(
        `Digitized PDF page 1 (${res.entry_count} positions). Status summary: ${JSON.stringify(
          res.status_summary
        )}. All OCR readings remain unapproved proposals pending specialist inspection.`
      );
      setSelectedId(null);
      await loadEntries();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to digitize PDF page 1.");
    } finally {
      setDigitizing(false);
    }
  };

  const handleSaveReview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail) return;
    setSaving(true);
    setNotice(null);
    try {
      const alts = altText
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean)
        .map((reading) => ({ reading, basis: "specialist_alternative" }));

      const res = await knowledgeApi.reviewReference64Entry(String(detail.item.id), {
        mapping_status: reviewStatus,
        reviewer_id: "researcher",
        human_transcription: humanTranscription.trim() || null,
        phonetic_interpretation: phoneticInterp.trim() || null,
        alternative_interpretations: alts,
        script_id: scriptId || null,
        grapheme_id: graphemeId || null,
        phonetic_unit_id: phoneticUnitId || null,
        mula_varna_id: mulaVarnaId || null,
        review_notes: reviewNotes.trim() || undefined,
      });
      const newId = String(res.item.id);
      setNotice(
        `Created immutable version v${String(res.item.version)} for position #${String(
          res.item.numeric_value
        )} (${reviewStatus}); previous version preserved as SUPERSEDED.`
      );
      setSelectedId(newId);
      await loadEntries();
      await loadDetail(newId);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to save review version.");
    } finally {
      setSaving(false);
    }
  };

  const handleFindSimilar = async () => {
    if (!detail) return;
    const res = await knowledgeApi.findSimilarGlyphs("reference_entry", String(detail.item.id), 6);
    setSimilarMatches(res.matches);
  };

  const selectedItem = detail?.item ?? null;
  const ocrCandidates = Array.isArray(selectedItem?.ocr_candidates_json)
    ? (selectedItem?.ocr_candidates_json as Array<Record<string, unknown>>)
    : [];
  const visDesc = (selectedItem?.visual_descriptor_json as Record<string, unknown> | null) ?? null;

  return (
    <div className="flex flex-col gap-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-main-heading">1–64 Numbered Symbol Reference Explorer</h1>
          <p className="text-secondary-ui mt-1">
            First-class digitization of supplied PDF Page 1 (64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು). Original glyph crops,
            multi-candidate OCR proposals, CV topology descriptors, and immutable versioned human review.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {table && (
            <button
              type="button"
              onClick={() => setShowOverlay((v) => !v)}
              className="btn-secondary btn-compact"
            >
              <Eye className="w-3.5 h-3.5" />
              {showOverlay ? "Hide Page 1 Overlay" : "Inspect Full Page 1"}
            </button>
          )}
          <button
            type="button"
            disabled={digitizing}
            onClick={() => handleDigitize(false)}
            className="btn-primary btn-compact"
          >
            <ScanLine className="w-3.5 h-3.5" />
            {digitizing ? "Digitizing PDF Page 1…" : "Digitize PDF Page 1 (1–64)"}
          </button>
          {table && (
            <button
              type="button"
              disabled={digitizing}
              onClick={() => handleDigitize(true)}
              className="btn-secondary btn-compact"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Re-extract
            </button>
          )}
        </div>
      </div>

      {notice && (
        <div className="panel-compact bg-[var(--brand-surface-light)] border-[var(--brand-border)] text-[var(--brand-text-deep)] text-[13px]">
          {notice}
        </div>
      )}

      {/* Status Summary Bar */}
      {table && (
        <div className="grid grid-cols-2 sm:grid-cols-6 gap-3">
          <div className="panel-compact">
            <div className="text-metadata">Extracted / Expected</div>
            <div className="text-[18px] font-semibold font-mono-tech">
              {String(table.extracted_entries)} / {String(table.expected_entries)}
            </div>
          </div>
          <div className="panel-compact">
            <div className="text-metadata">Printed Page</div>
            <div className="text-[18px] font-semibold font-mono-tech">
              {String(table.printed_page_number || "p.1")}
            </div>
          </div>
          <div className="panel-compact">
            <div className="text-metadata">OCR Proposed</div>
            <div className="text-[18px] font-semibold font-mono-tech">
              {statusSummary.OCR_PROPOSED ?? 0}
            </div>
          </div>
          <div className="panel-compact">
            <div className="text-metadata">Unresolved</div>
            <div className="text-[18px] font-semibold font-mono-tech">
              {statusSummary.UNRESOLVED ?? 0}
            </div>
          </div>
          <div className="panel-compact">
            <div className="text-metadata">Human Reviewed</div>
            <div className="text-[18px] font-semibold font-mono-tech">
              {statusSummary.HUMAN_REVIEWED ?? 0}
            </div>
          </div>
          <div className="panel-compact">
            <div className="text-metadata">Approved</div>
            <div className="text-[18px] font-semibold font-mono-tech text-[var(--brand-primary)]">
              {statusSummary.APPROVED ?? 0}
            </div>
          </div>
        </div>
      )}

      {/* Full Page 1 Overlay Viewer */}
      {showOverlay && table && (
        <div className="panel-surface flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <div className="text-[13px] font-semibold">
              Supplied PDF Page {String(table.pdf_page_index)} · SHA-256{" "}
              <span className="font-mono-tech text-[var(--text-secondary)]">
                {String(table.source_sha256).slice(0, 16)}…
              </span>
            </div>
            <div className="inline-flex rounded-[6px] border border-[var(--border-neutral)] overflow-hidden text-[12px]">
              {(["overlay", "original"] as const).map((v) => (
                <button
                  key={v}
                  type="button"
                  onClick={() => setOverlayVariant(v)}
                  className={`px-3 py-1 capitalize ${
                    overlayVariant === v
                      ? "bg-[var(--brand-primary)] text-white"
                      : "bg-[var(--bg-surface)] text-[var(--text-secondary)]"
                  }`}
                >
                  {v}
                </button>
              ))}
            </div>
          </div>
          <div className="max-h-[540px] overflow-auto bg-[#EFEEE9] rounded-[8px] p-3 flex justify-center">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={knowledgeApi.reference64TableImageUrl(String(table.id), overlayVariant)}
              alt="1–64 Reference Page 1"
              className="max-h-[500px] w-auto rounded border border-[var(--border-neutral)] bg-white"
            />
          </div>
        </div>
      )}

      {loading ? (
        <div className="panel-surface text-secondary-ui">Loading 1–64 reference entries…</div>
      ) : entries.length === 0 ? (
        <div className="panel-surface text-secondary-ui">
          The 1–64 reference table from PDF Page 1 has not been digitized yet. Click{" "}
          <strong>Digitize PDF Page 1 (1–64)</strong> above to extract all 64 original glyph crops and
          multi-candidate OCR proposals without fabricating characters.
        </div>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-[1fr_420px] gap-5 items-start">
          {/* Left: 64-Entry Visual Grid */}
          <div className="panel-surface p-0 overflow-hidden">
            <div className="px-4 py-3 bg-[var(--bg-surface-secondary)] border-b border-[var(--border-neutral)] flex flex-wrap items-center justify-between gap-2">
              <span className="text-[13px] font-semibold">
                Positions 1–64 ({entries.length} shown)
              </span>
              <select
                className="input-standard !w-auto text-[12px]"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="">All Statuses</option>
                <option value="OCR_PROPOSED">OCR Proposed</option>
                <option value="UNRESOLVED">Unresolved</option>
                <option value="HUMAN_REVIEWED">Human Reviewed</option>
                <option value="APPROVED">Approved</option>
                <option value="REJECTED">Rejected</option>
              </select>
            </div>
            <div className="p-4 grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-8 gap-2.5">
              {entries.map((entry) => {
                const isSel = selectedId === String(entry.id);
                return (
                  <button
                    key={String(entry.id)}
                    type="button"
                    onClick={() => setSelectedId(String(entry.id))}
                    className={`p-2 rounded-[8px] border text-left flex flex-col gap-1.5 transition-colors ${
                      isSel
                        ? "border-[var(--brand-primary)] bg-[var(--brand-surface-light)]"
                        : "border-[var(--border-neutral)] bg-[var(--bg-page)] hover:border-[var(--brand-border)]"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono-tech text-[12px] font-semibold text-[var(--brand-text-deep)]">
                        #{String(entry.numeric_value)}
                      </span>
                      <span className="text-[10px] font-mono-tech text-[var(--text-secondary)]">
                        v{String(entry.version)}
                      </span>
                    </div>
                    <div className="h-[46px] rounded bg-white border border-[var(--border-neutral)] flex items-center justify-center overflow-hidden p-1">
                      {entry.glyph_crop_uri ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img
                          src={knowledgeApi.reference64CropUrl(String(entry.id), "glyph")}
                          alt={`Glyph #${String(entry.numeric_value)}`}
                          className="max-h-full max-w-full object-contain"
                        />
                      ) : (
                        <span className="text-[10px] text-[var(--text-secondary)]">Missing</span>
                      )}
                    </div>
                    <div className="text-[12px] font-medium truncate">
                      {entry.human_transcription
                        ? String(entry.human_transcription)
                        : entry.raw_ocr
                          ? `OCR: ${String(entry.raw_ocr)}`
                          : "Unresolved"}
                    </div>
                    <StatusBadge status={String(entry.mapping_status)} compact />
                  </button>
                );
              })}
            </div>
          </div>

          {/* Right: Specialist Review Inspector */}
          <div className="panel-compact flex flex-col gap-4">
            {!selectedItem ? (
              <p className="text-secondary-ui">Select any of the 64 positions to inspect and review.</p>
            ) : (
              <>
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <div className="text-subheading font-mono-tech">
                      Position #{String(selectedItem.numeric_value)} · v{String(selectedItem.version)}
                    </div>
                    <div className="text-metadata font-mono-tech">
                      PDF p.{String(selectedItem.pdf_page_index)} (printed{" "}
                      {String(selectedItem.printed_page_number || "—")})
                    </div>
                  </div>
                  <StatusBadge status={String(selectedItem.mapping_status)} compact />
                </div>

                {/* Preserved Crops (Original / Enhanced / Number+Glyph Pair) */}
                <div className="flex flex-col gap-2">
                  <div className="flex items-center justify-between">
                    <span className="text-[12px] font-medium text-[var(--text-secondary)]">
                      Preserved Source Crop
                    </span>
                    <div className="inline-flex rounded-[6px] border border-[var(--border-neutral)] overflow-hidden text-[11px]">
                      {(["glyph", "enhanced", "pair"] as const).map((v) => (
                        <button
                          key={v}
                          type="button"
                          onClick={() => setCropVariant(v)}
                          className={`px-2 py-0.5 capitalize ${
                            cropVariant === v
                              ? "bg-[var(--brand-primary)] text-white"
                              : "bg-[var(--bg-surface)] text-[var(--text-secondary)]"
                          }`}
                        >
                          {v}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="h-[110px] rounded-[8px] border border-[var(--border-neutral)] bg-white flex items-center justify-center p-2">
                    {selectedItem.glyph_crop_uri ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={knowledgeApi.reference64CropUrl(String(selectedItem.id), cropVariant)}
                        alt={`Position #${String(selectedItem.numeric_value)} ${cropVariant}`}
                        className="max-h-full max-w-full object-contain"
                      />
                    ) : (
                      <span className="text-metadata">No automated crop extracted</span>
                    )}
                  </div>
                </div>

                {/* Multi-Candidate OCR & Uncertainty */}
                <div className="p-3 rounded-[8px] bg-[var(--bg-page)] border border-[var(--border-neutral)] flex flex-col gap-2">
                  <div className="flex justify-between text-[12px]">
                    <span className="text-[var(--text-secondary)]">OCR Proposal (Unverified)</span>
                    <span className="font-mono-tech font-semibold">
                      {String(selectedItem.raw_ocr || "none")}
                      {selectedItem.ocr_confidence != null
                        ? ` (${Math.round(Number(selectedItem.ocr_confidence) * 100)}%)`
                        : ""}
                    </span>
                  </div>
                  {ocrCandidates.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {ocrCandidates.map((c, i) => (
                        <button
                          key={`${String(c.text)}-${i}`}
                          type="button"
                          onClick={() => setHumanTranscription(String(c.text || ""))}
                          className="btn-secondary btn-compact font-mono-tech !text-[11px]"
                          title="Copy candidate into Human Transcription box (still requires explicit Save)"
                        >
                          {String(c.text)} · {Math.round(Number(c.score || 0) * 100)}%
                        </button>
                      ))}
                    </div>
                  )}
                  {selectedItem.uncertainty_explanation ? (
                    <p className="text-[11px] text-[var(--accent-hover)]">
                      {String(selectedItem.uncertainty_explanation)}
                    </p>
                  ) : null}
                  {visDesc && (
                    <div className="text-[11px] font-mono-tech text-[var(--text-secondary)] pt-1 border-t border-[var(--border-neutral)]">
                      CV Topology: components={String(visDesc.component_count ?? 0)} · holes=
                      {String(visDesc.hole_count ?? 0)} · Euler={String(visDesc.euler_number ?? 0)} ·
                      endpoints={String(visDesc.endpoint_count ?? 0)}
                    </div>
                  )}
                </div>

                {/* Specialist Versioned Review Form */}
                <form onSubmit={handleSaveReview} className="flex flex-col gap-2.5">
                  <div className="text-[12px] font-semibold">
                    Create Immutable Review Version (v{Number(selectedItem.version) + 1})
                  </div>
                  <input
                    className="input-standard"
                    placeholder="Human-reviewed transcription (e.g. ಅ, ಕ್)"
                    value={humanTranscription}
                    onChange={(e) => setHumanTranscription(e.target.value)}
                  />
                  <input
                    className="input-standard"
                    placeholder="Phonetic interpretation (IPA / articulation note)"
                    value={phoneticInterp}
                    onChange={(e) => setPhoneticInterp(e.target.value)}
                  />
                  <input
                    className="input-standard text-[12px]"
                    placeholder="Alternative interpretations (comma-separated)"
                    value={altText}
                    onChange={(e) => setAltText(e.target.value)}
                  />
                  <div className="grid grid-cols-2 gap-2">
                    <select
                      className="input-standard text-[12px]"
                      value={scriptId}
                      onChange={(e) => setScriptId(e.target.value)}
                    >
                      <option value="">Script (optional)</option>
                      {scripts.map((s) => (
                        <option key={String(s.id)} value={String(s.id)}>
                          {String(s.canonical_name)}
                        </option>
                      ))}
                    </select>
                    <select
                      className="input-standard text-[12px]"
                      value={graphemeId}
                      onChange={(e) => setGraphemeId(e.target.value)}
                    >
                      <option value="">Grapheme (optional)</option>
                      {graphemes.map((g) => (
                        <option key={String(g.id)} value={String(g.id)}>
                          {String(g.canonical_symbol)}
                        </option>
                      ))}
                    </select>
                    <select
                      className="input-standard text-[12px]"
                      value={phoneticUnitId}
                      onChange={(e) => setPhoneticUnitId(e.target.value)}
                    >
                      <option value="">Phonetic Unit</option>
                      {phoneticUnits.map((p) => (
                        <option key={String(p.id)} value={String(p.id)}>
                          {String(p.canonical_identifier)}
                        </option>
                      ))}
                    </select>
                    <select
                      className="input-standard text-[12px]"
                      value={mulaVarnaId}
                      onChange={(e) => setMulaVarnaId(e.target.value)}
                    >
                      <option value="">Mula-Varna</option>
                      {mulaVarnas.map((m) => (
                        <option key={String(m.id)} value={String(m.id)}>
                          {String(m.canonical_identifier)}
                        </option>
                      ))}
                    </select>
                  </div>
                  <select
                    className="input-standard text-[12px]"
                    value={reviewStatus}
                    onChange={(e) => setReviewStatus(e.target.value as MappingStatus)}
                  >
                    <option value="HUMAN_REVIEWED">HUMAN_REVIEWED</option>
                    <option value="APPROVED">APPROVED (Projects to FalkorDB)</option>
                    <option value="UNRESOLVED">UNRESOLVED</option>
                    <option value="REJECTED">REJECTED</option>
                  </select>
                  <input
                    className="input-standard text-[12px]"
                    placeholder="Review justification / palaeographic note"
                    value={reviewNotes}
                    onChange={(e) => setReviewNotes(e.target.value)}
                  />
                  <button type="submit" disabled={saving} className="btn-accent btn-compact w-full">
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    {saving ? "Saving Immutable Version…" : "Save Versioned Review"}
                  </button>
                </form>

                {/* CV Visual Similarity Lookup */}
                <div className="pt-2 border-t border-[var(--border-neutral)] flex flex-col gap-2">
                  <button
                    type="button"
                    onClick={handleFindSimilar}
                    className="btn-secondary btn-compact w-full"
                  >
                    <Sparkles className="w-3.5 h-3.5" />
                    Find Visually Similar Glyphs (CV Shape & Topology)
                  </button>
                  {similarMatches.length > 0 && (
                    <div className="flex flex-col gap-1.5">
                      {similarMatches.map((m) => (
                        <div
                          key={String(m.id)}
                          className="p-2 rounded bg-[var(--bg-page)] border border-[var(--border-neutral)] flex items-center justify-between text-[11px] font-mono-tech"
                        >
                          <span className="truncate">{String(m.label)}</span>
                          <span className="font-semibold text-[var(--brand-primary)]">
                            {Math.round(Number(m.overall_visual_similarity || 0) * 100)}%
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Version History */}
                {detail && detail.version_history.length > 0 && (
                  <div className="pt-2 border-t border-[var(--border-neutral)] flex flex-col gap-1.5">
                    <div className="text-[12px] font-semibold flex items-center gap-1.5">
                      <History className="w-3.5 h-3.5 text-[var(--brand-primary)]" />
                      Immutable Version History ({detail.version_history.length})
                    </div>
                    {detail.version_history.map((h) => (
                      <div
                        key={String(h.id)}
                        className="p-2 rounded bg-[var(--bg-page)] border border-[var(--border-neutral)] text-[11px] flex items-center justify-between gap-2"
                      >
                        <div className="min-w-0">
                          <div className="font-mono-tech font-medium">
                            v{String(h.version)} · {String(h.human_transcription || h.raw_ocr || "—")}
                          </div>
                          {h.review_notes ? (
                            <div className="text-[var(--text-secondary)] truncate">
                              {String(h.review_notes)}
                            </div>
                          ) : null}
                        </div>
                        <StatusBadge status={String(h.mapping_status)} compact />
                      </div>
                    ))}
                  </div>
                )}

                {detail && detail.numeric_mappings.length > 0 && (
                  <div className="pt-2 border-t border-[var(--border-neutral)] flex flex-col gap-1">
                    <div className="text-[12px] font-semibold flex items-center gap-1.5">
                      <Layers className="w-3.5 h-3.5 text-[var(--brand-primary)]" />
                      Linked Numeric-Phonetic Mappings ({detail.numeric_mappings.length})
                    </div>
                    {detail.numeric_mappings.map((m) => (
                      <div key={String(m.id)} className="text-[11px] font-mono-tech text-[var(--text-secondary)]">
                        v{String(m.version)} · {String(m.mapping_type)} · {String(m.transliteration || "—")} (
                        {String(m.review_status)})
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
