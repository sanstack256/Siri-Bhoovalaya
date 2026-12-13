"use client";

import React, { useEffect, useState } from "react";
import { BookText, Search, CheckCircle2, AlertTriangle, History } from "lucide-react";
import { stage4Api } from "@/lib/stage4Api";

export default function PoemExplorerPage() {
  const [poems, setPoems] = useState<Array<Record<string, unknown>>>([]);
  const [selectedPoemId, setSelectedPoemId] = useState<string>("");
  const [verses, setVerses] = useState<Array<Record<string, unknown>>>([]);
  const [selectedVerse, setSelectedVerse] = useState<Record<string, unknown> | null>(null);
  const [transcriptions, setTranscriptions] = useState<Array<Record<string, unknown>>>([]);

  const [searchQuery, setSearchQuery] = useState<string>("");
  const [searchRes, setSearchRes] = useState<{
    exact_matches: Array<Record<string, unknown>>;
    near_and_partial_matches: Array<Record<string, unknown>>;
    policy_note?: string;
  } | null>(null);

  const [editKannada, setEditKannada] = useState<string>("");
  const [editTranslit, setEditTranslit] = useState<string>("");
  const [editTranslation, setEditTranslation] = useState<string>("");
  const [editVerseNo, setEditVerseNo] = useState<string>("");
  const [editStatus, setEditStatus] = useState<string>("REVIEWED");
  const [editNotes, setEditNotes] = useState<string>("");
  const [saveMsg, setSaveMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  async function loadPoems() {
    setLoading(true);
    setError(null);
    try {
      const res = await stage4Api.listPoems();
      setPoems(res.items);
      const pid = selectedPoemId || String(res.items[0]?.id || "");
      if (pid) {
        setSelectedPoemId(pid);
        const vRes = await stage4Api.listPoemVerses(pid);
        setVerses(vRes.items);
        if (vRes.items.length > 0 && !selectedVerse) {
          await loadVerseDetail(String(vRes.items[0].id));
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load poem corpus.");
    } finally {
      setLoading(false);
    }
  }

  async function loadVerseDetail(verseId: string) {
    setSaveMsg(null);
    const det = await stage4Api.getPoemVerse(verseId);
    setSelectedVerse(det.item);
    setTranscriptions(det.transcriptions);
    setEditKannada(String(det.item.reviewed_kannada_text || det.item.raw_ocr_text || ""));
    setEditTranslit(String(det.item.transliteration || ""));
    setEditTranslation(String(det.item.translation || ""));
    setEditVerseNo(String(det.item.verse_number || ""));
    setEditStatus(String(det.item.reviewer_status === "RAW_OCR_ONLY" ? "REVIEWED" : det.item.reviewer_status || "REVIEWED"));
    setEditNotes("");
  }

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    if (!searchQuery.trim()) {
      setSearchRes(null);
      return;
    }
    const res = await stage4Api.searchPoems({
      query: searchQuery,
      poem_document_id: selectedPoemId || undefined,
      include_raw_ocr: true,
      include_transliteration: true,
      include_translation: true,
    });
    setSearchRes(res);
  }

  async function handleSaveReview(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedVerse) return;
    setSaveMsg(null);
    try {
      await stage4Api.reviewPoemVerse(String(selectedVerse.id), {
        reviewer_id: "researcher",
        reviewed_kannada_text: editKannada,
        transliteration: editTranslit || undefined,
        translation: editTranslation || undefined,
        verse_number: editVerseNo || undefined,
        reviewer_status: editStatus,
        review_notes: editNotes || "Human transcription verification",
      });
      await loadVerseDetail(String(selectedVerse.id));
      await loadPoems();
      setSaveMsg("Saved new versioned transcription (original raw OCR preserved unchanged).");
    } catch (err) {
      setSaveMsg(err instanceof Error ? err.message : "Failed to save transcription.");
    }
  }

  useEffect(() => {
    loadPoems();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="space-y-[28px]">
      <div>
        <h1 className="text-[26px] font-semibold text-[var(--text-primary)] tracking-tight">
          Poem Explorer & Source-Linked Kannada Corpus
        </h1>
        <p className="text-[14px] text-[var(--text-secondary)] mt-1">
          Inspect original photographed Kannada verse crops alongside primary and alternative raw OCR outputs.
          Human corrections create immutable transcription versions without ever overwriting raw OCR.
        </p>
      </div>

      {error && (
        <div className="p-4 rounded-[8px] bg-[var(--accent-surface-light)] border border-[var(--accent-border)] text-[13px] flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-[var(--accent-primary)]" />
          <span>{error}</span>
        </div>
      )}

      {/* Search Bar */}
      <form
        onSubmit={handleSearch}
        className="p-[16px] rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] flex flex-wrap gap-3 items-center"
      >
        <div className="relative flex-1 min-w-[240px]">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-[var(--text-secondary)]" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search exact Kannada text, candidate decoded sequence, transliteration, or translation..."
            className="w-full h-[40px] pl-9 pr-3 rounded-[8px] border border-[var(--border-neutral)] text-[14px] bg-[var(--bg-surface)]"
          />
        </div>
        <button
          type="submit"
          className="h-[40px] px-4 rounded-[8px] bg-[var(--brand-primary)] text-white text-[14px] font-medium"
        >
          Search Poem Corpus
        </button>
        {searchRes && (
          <button
            type="button"
            onClick={() => {
              setSearchQuery("");
              setSearchRes(null);
            }}
            className="h-[40px] px-3 rounded-[8px] border border-[var(--border-neutral)] text-[13px]"
          >
            Clear
          </button>
        )}
      </form>

      {searchRes && (
        <section className="p-[20px] rounded-[10px] bg-[var(--bg-surface)] border border-[var(--brand-border)] space-y-3">
          <div className="text-[15px] font-semibold text-[var(--brand-text-deep)]">
            Search Results — Exact Reviewed Matches ({searchRes.exact_matches.length}) vs Near / Partial / Raw OCR ({searchRes.near_and_partial_matches.length})
          </div>
          {searchRes.policy_note && (
            <div className="text-[12px] text-[var(--text-secondary)]">{searchRes.policy_note}</div>
          )}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="space-y-2">
              <div className="text-[12px] font-semibold uppercase text-[var(--brand-primary)]">Exact Matches</div>
              {searchRes.exact_matches.length === 0 ? (
                <div className="text-[12px] text-[var(--text-secondary)]">None found.</div>
              ) : (
                searchRes.exact_matches.map((m) => (
                  <button
                    key={String(m.verse_id)}
                    type="button"
                    onClick={() => loadVerseDetail(String(m.verse_id))}
                    className="w-full text-left p-3 rounded-[8px] border border-[var(--brand-border)] bg-[var(--brand-surface-light)]"
                  >
                    <div className="text-[12px] font-mono-tech font-semibold">
                      Verse {String(m.verse_number || "unnumbered")} · PDF p.{String(m.pdf_page_index)} · {String(m.matched_layer)}
                    </div>
                    <div className="text-[13px] mt-1 line-clamp-2">
                      {String(m.reviewed_kannada_text || m.raw_ocr_text || "")}
                    </div>
                  </button>
                ))
              )}
            </div>
            <div className="space-y-2">
              <div className="text-[12px] font-semibold uppercase text-[var(--accent-primary)]">
                Near / Partial / Raw OCR / Phonetic (Not Proof)
              </div>
              {searchRes.near_and_partial_matches.length === 0 ? (
                <div className="text-[12px] text-[var(--text-secondary)]">None found.</div>
              ) : (
                searchRes.near_and_partial_matches.map((m) => (
                  <button
                    key={String(m.verse_id)}
                    type="button"
                    onClick={() => loadVerseDetail(String(m.verse_id))}
                    className="w-full text-left p-3 rounded-[8px] border border-[var(--accent-border)] bg-[var(--accent-surface-light)]"
                  >
                    <div className="text-[12px] font-mono-tech font-semibold">
                      [{String(m.match_type)}] sim={String(m.similarity_score)} · Verse {String(m.verse_number || "unnumbered")} · PDF p.{String(m.pdf_page_index)}
                    </div>
                    <div className="text-[13px] mt-1 line-clamp-2">
                      {String(m.reviewed_kannada_text || m.raw_ocr_text || "")}
                    </div>
                  </button>
                ))
              )}
            </div>
          </div>
        </section>
      )}

      {loading ? (
        <div className="p-8 text-center text-[14px] text-[var(--text-secondary)]">Loading poem verses...</div>
      ) : poems.length === 0 ? (
        <div className="p-10 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] text-center space-y-2">
          <BookText className="w-8 h-8 mx-auto text-[var(--brand-primary)]" />
          <div className="text-[15px] font-semibold">No Poem Corpus Digitised Yet</div>
          <p className="text-[13px] text-[var(--text-secondary)]">
            Ingest the supplied 69-page PDF in the Reference PDF Explorer to digitise the Kannada verses automatically.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          {/* Verse List */}
          <div className="lg:col-span-4 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] flex flex-col max-h-[820px]">
            <div className="p-[14px] border-b border-[var(--border-neutral)] text-[13px] font-semibold flex items-center justify-between">
              <span>Segmented Verses ({verses.length})</span>
              <span className="text-[11px] font-mono-tech text-[var(--text-secondary)]">
                Reviewed: {verses.filter((v) => v.reviewer_status === "REVIEWED" || v.reviewer_status === "APPROVED").length}
              </span>
            </div>
            <div className="overflow-y-auto divide-y divide-[var(--border-neutral)]">
              {verses.map((v) => {
                const active = selectedVerse?.id === v.id;
                return (
                  <button
                    key={String(v.id)}
                    type="button"
                    onClick={() => loadVerseDetail(String(v.id))}
                    className={`w-full text-left p-3 space-y-1 ${
                      active ? "bg-[var(--brand-surface-light)]" : "hover:bg-[var(--bg-surface-secondary)]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[13px] font-semibold font-mono-tech">
                        {v.verse_number ? `Verse || ${String(v.verse_number)} ||` : "Unnumbered Block"}
                      </span>
                      <span
                        className={`text-[10px] font-mono-tech px-1.5 py-0.5 rounded border ${
                          v.reviewer_status === "REVIEWED" || v.reviewer_status === "APPROVED"
                            ? "bg-[var(--brand-surface-light)] text-[var(--brand-text-deep)] border-[var(--brand-border)]"
                            : "bg-[var(--accent-surface-light)] text-[var(--accent-primary)] border-[var(--accent-border)]"
                        }`}
                      >
                        {String(v.reviewer_status)}
                      </span>
                    </div>
                    <div className="text-[11px] text-[var(--text-secondary)] font-mono-tech">
                      PDF p.{String(v.pdf_page_index)}
                      {v.printed_page_number ? ` · Printed -${String(v.printed_page_number)}-` : ""}
                    </div>
                    <div className="text-[12px] text-[var(--text-primary)] line-clamp-2">
                      {String(v.reviewed_kannada_text || v.raw_ocr_text || "(empty)")}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Side-by-Side Image Crop + Multi-Layer Transcription Workbench */}
          <div className="lg:col-span-8 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-[20px] space-y-5">
            {selectedVerse ? (
              <>
                <div className="border-b border-[var(--border-neutral)] pb-3">
                  <h2 className="text-[19px] font-semibold">
                    {selectedVerse.verse_number
                      ? `Verse || ${String(selectedVerse.verse_number)} ||`
                      : "Unnumbered Verse / Prose Region"}{" "}
                    · PDF p.{String(selectedVerse.pdf_page_index)}
                  </h2>
                  <div className="text-[12px] font-mono-tech text-[var(--text-secondary)] mt-0.5">
                    Printed page: {String(selectedVerse.printed_page_number || "unidentified")} · Active transcription v
                    {String(selectedVerse.active_transcription_version)} · Status: {String(selectedVerse.reviewer_status)}
                  </div>
                </div>

                {/* Original Image Crop */}
                <div className="rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] overflow-hidden">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={stage4Api.poemVerseImageUrl(String(selectedVerse.id))}
                    alt="Original Kannada verse page crop"
                    className="w-full max-h-[360px] object-contain"
                  />
                </div>

                {/* Strictly Separated Read-Only Raw OCR + Alternative OCR */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
                    <div className="text-[11px] font-semibold uppercase text-[var(--text-secondary)] mb-1">
                      Immutable Raw Primary OCR
                    </div>
                    <div className="text-[13px] whitespace-pre-wrap leading-relaxed">
                      {String(selectedVerse.raw_ocr_text || "(none)")}
                    </div>
                  </div>
                  <div className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
                    <div className="text-[11px] font-semibold uppercase text-[var(--text-secondary)] mb-1">
                      Alternative OCR & Version History ({transcriptions.length})
                    </div>
                    <div className="space-y-2 max-h-[180px] overflow-y-auto">
                      {transcriptions.map((t) => (
                        <div
                          key={String(t.id)}
                          className="p-2 rounded bg-[var(--bg-surface)] border border-[var(--border-neutral)] text-[12px]"
                        >
                          <div className="text-[10px] font-mono-tech text-[var(--text-secondary)] flex items-center gap-1">
                            <History className="w-3 h-3" />
                            v{String(t.version_number)} · {String(t.transcription_kind)}
                            {t.confidence !== null && t.confidence !== undefined
                              ? ` · conf=${String(t.confidence)}`
                              : ""}
                          </div>
                          <div className="mt-1 whitespace-pre-wrap">{String(t.text_content)}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>

                {/* Human Review Form */}
                <form
                  onSubmit={handleSaveReview}
                  className="p-[16px] rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] space-y-3"
                >
                  <div className="text-[14px] font-semibold flex items-center gap-2">
                    <CheckCircle2 className="w-4 h-4 text-[var(--brand-primary)]" />
                    Human-Reviewed Kannada Transcription (Appends Immutable Version)
                  </div>
                  <div>
                    <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                      Reviewed Kannada Text
                    </label>
                    <textarea
                      value={editKannada}
                      onChange={(e) => setEditKannada(e.target.value)}
                      rows={3}
                      className="w-full p-2.5 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[14px]"
                    />
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                        Transliteration (stored separately)
                      </label>
                      <input
                        type="text"
                        value={editTranslit}
                        onChange={(e) => setEditTranslit(e.target.value)}
                        className="w-full h-[36px] px-2.5 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px]"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                        Translation (stored separately)
                      </label>
                      <input
                        type="text"
                        value={editTranslation}
                        onChange={(e) => setEditTranslation(e.target.value)}
                        className="w-full h-[36px] px-2.5 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px]"
                      />
                    </div>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div>
                      <label className="block text-[11px] text-[var(--text-secondary)] mb-1">Verse Number</label>
                      <input
                        type="text"
                        value={editVerseNo}
                        onChange={(e) => setEditVerseNo(e.target.value)}
                        className="w-full h-[36px] px-2.5 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px] font-mono-tech"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] text-[var(--text-secondary)] mb-1">Review Status</label>
                      <select
                        value={editStatus}
                        onChange={(e) => setEditStatus(e.target.value)}
                        className="w-full h-[36px] px-2 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[12px]"
                      >
                        <option value="REVIEWED">REVIEWED</option>
                        <option value="APPROVED">APPROVED</option>
                        <option value="NEEDS_CORRECTION">NEEDS_CORRECTION</option>
                        <option value="DISPUTED">DISPUTED</option>
                      </select>
                    </div>
                    <div>
                      <label className="block text-[11px] text-[var(--text-secondary)] mb-1">Review Notes</label>
                      <input
                        type="text"
                        value={editNotes}
                        onChange={(e) => setEditNotes(e.target.value)}
                        placeholder="Basis of correction..."
                        className="w-full h-[36px] px-2.5 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px]"
                      />
                    </div>
                  </div>
                  <div className="flex items-center justify-between gap-3">
                    <button
                      type="submit"
                      className="h-[36px] px-4 rounded-[8px] bg-[var(--brand-primary)] text-white text-[13px] font-medium"
                    >
                      Save Versioned Transcription
                    </button>
                    {saveMsg && <span className="text-[12px] text-[var(--brand-text-deep)]">{saveMsg}</span>}
                  </div>
                </form>
              </>
            ) : (
              <div className="text-[14px] text-[var(--text-secondary)]">Select a verse to inspect and review.</div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
