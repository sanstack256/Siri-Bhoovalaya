"""Stage 4 Poem Digitisation, Multi-Recipe Kannada OCR, Verse Segmentation,
Versioned Human Review, Matrix-to-Poem Link Proposal, and Source-Linked Poem Search.

Strict separation of layers:
1. Original page image & verse region crop (immutable in MinIO)
2. Raw primary OCR (`RAW_OCR_PRIMARY`) + alternative OCR (`RAW_OCR_ALTERNATIVE`)
3. Human-reviewed Kannada transcription (`HUMAN_REVIEWED`)
4. Versioned normalized Kannada text (`norm-v1.0`)
5. Transliteration (separate)
6. Translation (separate)
Raw OCR is NEVER overwritten by reviewed or normalized text.
"""

from datetime import datetime, timezone
from difflib import SequenceMatcher
import re
import unicodedata
import uuid

import cv2
import fitz
import numpy as np
from PIL import Image
import pytesseract
from sqlalchemy.orm import Session

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.db.models import ReviewEvent
from siri_bhoovalaya.db.stage4_models import (
    MatrixExemplar,
    MatrixPoemLink,
    PoemDocument,
    PoemTranscription,
    PoemVerse,
    ReferenceDocument,
    ReferenceDocumentPage,
    TextRegion,
)
from siri_bhoovalaya.graph.repository import enqueue_graph_projection
from siri_bhoovalaya.knowledge.services.normalization import normalize_passage_text
from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.storage.minio_adapter import get_storage

logger = get_logger(__name__)

_VERSE_SPLIT_RE = re.compile(r"(?:\|\||॥|\|\s*\|)\s*([\d೦-೯]{1,3})\s*(?:\|\||॥|\|\s*\|)")
_KANNADA_DIGIT_MAP = str.maketrans("೦೧೨೩೪೫೬೭೮೯", "0123456789")


def _to_ascii_digits(text: str) -> str:
    return text.translate(_KANNADA_DIGIT_MAP)


def _encode_png(bgr: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", bgr)
    if not ok:
        raise RuntimeError("Failed to encode PNG crop.")
    return buf.tobytes()


def _split_two_up_page_if_present(bgr: np.ndarray) -> list[tuple[dict, np.ndarray]]:
    """Detect whether a tall portrait photograph contains two vertically stacked facing book pages
    (e.g., PDF pages 67 and 68 showing printed pages -104-/-105- and -106-/-107-).

    Returns a list of (bbox_dict, cropped_bgr) regions.
    """
    h, w = bgr.shape[:2]
    if h < w * 1.25:
        return [({"x": 0, "y": 0, "w": w, "h": h}, bgr)]

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    # Search middle 20% band (40%..60% of height) for a horizontal spine/gutter or blank band
    y_start = int(h * 0.40)
    y_end = int(h * 0.60)
    band = gray[y_start:y_end, :]
    row_means = np.mean(band, axis=1)
    row_stds = np.std(band, axis=1)
    # Gutter is either a dark fold strip or a very uniform bright margin between two stacked pages
    # Check ink density across rows in the middle band
    _, bin_inv = cv2.threshold(band, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ink_density = np.mean(bin_inv > 0, axis=1)
    best_rel = int(np.argmin(ink_density + (row_stds / 255.0) * 0.25))
    split_y = y_start + best_rel

    # Confirm both halves have substantial text content
    top_half = bgr[:split_y, :]
    bot_half = bgr[split_y:, :]
    if top_half.shape[0] > h * 0.30 and bot_half.shape[0] > h * 0.30:
        return [
            ({"x": 0, "y": 0, "w": w, "h": split_y}, top_half),
            ({"x": 0, "y": split_y, "w": w, "h": h - split_y}, bot_half),
        ]
    return [({"x": 0, "y": 0, "w": w, "h": h}, bgr)]


def _run_kannada_ocr_recipes(bgr: np.ndarray) -> list[dict]:
    """Run two distinct Tesseract Kannada OCR preprocessing recipes so raw + alternative
    OCR candidates are both preserved with word-level confidence and uncertainty spans.
    """
    try:
        version = str(pytesseract.get_tesseract_version())
        installed = set(pytesseract.get_languages(config=""))
    except Exception as exc:  # noqa: BLE001
        logger.warning("poem_ocr_tesseract_unavailable", error=str(exc))
        return []

    primary_lang = "kan+eng" if ("kan" in installed and "eng" in installed) else ("kan" if "kan" in installed else "eng")
    alt_lang = "kan" if "kan" in installed else primary_lang

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape[:2]
    scale = 2.0 if max(h, w) < 1600 else 1.25
    up = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)

    # Recipe 1: CLAHE + Otsu binarization, kan+eng, PSM 6
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8)).apply(up)
    _, otsu = cv2.threshold(clahe, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    # Recipe 2: Median denoise + Adaptive Gaussian threshold, kan-only, PSM 4
    den = cv2.medianBlur(up, 3)
    adapt = cv2.adaptiveThreshold(den, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 12)

    recipes = [
        ("RAW_OCR_PRIMARY", otsu, primary_lang, "--psm 6", f"scale{scale}x_clahe_otsu_psm6"),
        ("RAW_OCR_ALTERNATIVE", adapt, alt_lang, "--psm 4", f"scale{scale}x_median_adaptgauss_psm4"),
    ]
    results: list[dict] = []
    for kind, proc_img, lang, cfg, recipe_name in recipes:
        pil = Image.fromarray(proc_img)
        try:
            data = pytesseract.image_to_data(pil, lang=lang, config=cfg, output_type=pytesseract.Output.DICT)
            raw_text = pytesseract.image_to_string(pil, lang=lang, config=cfg).strip()
        except Exception as exc:  # noqa: BLE001
            logger.warning("poem_ocr_recipe_failed", recipe=recipe_name, error=str(exc))
            continue

        confs: list[float] = []
        uncertain_spans: list[dict] = []
        for tok, c in zip(data.get("text", []), data.get("conf", [])):
            t = (tok or "").strip()
            if not t:
                continue
            try:
                cf = float(c) / 100.0
            except (TypeError, ValueError):
                cf = 0.0
            if cf >= 0:
                confs.append(cf)
                if cf < 0.65 and len(uncertain_spans) < 40:
                    uncertain_spans.append({"token": t, "confidence": round(cf, 3)})

        avg_conf = round(sum(confs) / len(confs), 4) if confs else None
        results.append(
            {
                "transcription_kind": kind,
                "text_content": raw_text,
                "ocr_engine": "tesseract",
                "ocr_version": version,
                "ocr_lang": lang,
                "preprocessing_recipe": recipe_name,
                "confidence": avg_conf,
                "uncertainty_spans": uncertain_spans,
            }
        )
    return results


def _segment_verses_from_ocr(raw_text: str) -> list[dict]:
    """Segment OCR text by printed verse markers (`|| N ||`, `॥ N ॥`) without inventing numbers."""
    if not raw_text or not raw_text.strip():
        return []

    matches = list(_VERSE_SPLIT_RE.finditer(raw_text))
    if not matches:
        return [
            {
                "verse_number": None,
                "text": raw_text.strip(),
                "uncertainty": "No explicit printed verse-number marker detected by OCR; requires human segmentation.",
            }
        ]

    segments: list[dict] = []
    cursor = 0
    for idx, m in enumerate(matches):
        end_pos = m.end()
        chunk = raw_text[cursor:end_pos].strip()
        v_num = _to_ascii_digits(m.group(1))
        if chunk:
            segments.append(
                {
                    "verse_number": v_num,
                    "text": chunk,
                    "uncertainty": None,
                }
            )
        cursor = end_pos

    # Preserve any trailing prose / Prakrit / Sanskrit section after the final numbered verse
    tail = raw_text[cursor:].strip()
    if len(tail) >= 15:
        segments.append(
            {
                "verse_number": None,
                "text": tail,
                "uncertainty": "Trailing unnumbered verse/prose block (e.g. Prakrit/Sanskrit/explanatory section); requires human review.",
            }
        )
    return segments


def digitise_poem_corpus_from_reference_pdf(
    db: Session,
    reference_document_id: str,
    *,
    poem_page_indices: list[int] | None = None,
    ocr_dpi: int = 220,
) -> PoemDocument:
    """Locate poem/prose pages in a ReferenceDocument, render crisp Kannada crops,
    run primary + alternative OCR recipes, segment verses, and persist immutable
    source-linked PoemDocument / TextRegion / PoemVerse / PoemTranscription rows.
    """
    ref_doc = db.query(ReferenceDocument).filter(ReferenceDocument.id == reference_document_id).first()
    if ref_doc is None:
        raise LookupError("ReferenceDocument not found.")

    existing = (
        db.query(PoemDocument)
        .filter(PoemDocument.reference_document_id == ref_doc.id)
        .first()
    )
    if existing is not None:
        v_count = db.query(PoemVerse).filter(PoemVerse.poem_document_id == existing.id).count()
        if v_count > 0:
            return existing

    # Identify candidate poem/prose pages (explicit list OR classified POEM_PAGE/EXPLANATORY_TEXT_PAGE + final 3 pages)
    all_pages = (
        db.query(ReferenceDocumentPage)
        .filter(ReferenceDocumentPage.reference_document_id == ref_doc.id)
        .order_by(ReferenceDocumentPage.pdf_page_index.asc())
        .all()
    )
    if poem_page_indices:
        target_pages = [p for p in all_pages if p.pdf_page_index in set(poem_page_indices)]
    else:
        target_pages = [
            p
            for p in all_pages
            if p.page_classification in ("POEM_PAGE", "EXPLANATORY_TEXT_PAGE")
            or p.pdf_page_index >= max(1, ref_doc.page_count - 2)
        ]

    if not target_pages:
        raise ValueError("No poem or explanatory-text pages found in reference document.")

    settings = get_settings()
    storage = get_storage()
    pdf_bytes = storage.get_bytes(ref_doc.storage_uri)
    pdf_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    zoom = ocr_dpi / 72.0
    mat = fitz.Matrix(zoom, zoom)

    poem_doc = existing or PoemDocument(
        id=str(uuid.uuid4()),
        reference_document_id=ref_doc.id,
        title=f"Supplied Kannada Verse & Explanatory Corpus ({ref_doc.filename})",
        language_hint="Kannada (with Prakrit/Sanskrit sections where present)",
        script_hint="Kannada",
        page_indices_json=[p.pdf_page_index for p in target_pages],
        source_notes="Extracted directly from photographed text pages of the supplied reference PDF. Raw OCR awaits human review.",
        review_status="AWAITING_REVIEW",
    )
    if existing is None:
        db.add(poem_doc)
        db.flush()

    enqueue_graph_projection(
        db=db,
        entity_type="PoemDocument",
        entity_id=poem_doc.id,
        operation="S4_UPSERT_POEM_DOC",
        payload={
            "id": poem_doc.id,
            "reference_document_id": ref_doc.id,
            "title": poem_doc.title,
            "language_hint": poem_doc.language_hint,
            "script_hint": poem_doc.script_hint,
            "review_status": poem_doc.review_status,
        },
    )

    printed_re = re.compile(r"[-–—]\s*(\d{2,3})\s*[-–—]")

    for rp in target_pages:
        page_obj = pdf_doc[rp.pdf_page_index - 1]
        pix = page_obj.get_pixmap(matrix=mat, alpha=False)
        rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

        # Apply recorded page orientation so Kannada lines are upright
        rot = int(rp.orientation_degrees or 0) % 360
        if rot == 90:
            bgr = cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE)
        elif rot == 180:
            bgr = cv2.rotate(bgr, cv2.ROTATE_180)
        elif rot == 270:
            bgr = cv2.rotate(bgr, cv2.ROTATE_90_COUNTERCLOCKWISE)

        sub_regions = _split_two_up_page_if_present(bgr)
        for r_idx, (bbox, crop_bgr) in enumerate(sub_regions, start=1):
            crop_key = f"reference/{ref_doc.id}/poems/p{rp.pdf_page_index:03d}_reg{r_idx:02d}.png"
            crop_stored = storage.put_bytes(
                settings.minio_bucket_derived, crop_key, _encode_png(crop_bgr), content_type="image/png"
            )

            ocr_runs = _run_kannada_ocr_recipes(crop_bgr)
            primary_ocr = ocr_runs[0] if ocr_runs else None
            alt_ocr = ocr_runs[1] if len(ocr_runs) > 1 else None
            primary_text = primary_ocr["text_content"] if primary_ocr else ""

            # Detect sub-page printed page number if visible in region top header
            sub_printed_no = rp.printed_page_number
            m_pno = printed_re.search(primary_text[:120])
            if m_pno:
                sub_printed_no = m_pno.group(1)

            region_type = "POEM_VERSE_BLOCK"
            if "ಪ್ರಾಕೃತ" in primary_text or "ಸಂಸ್ಕೃತ" in primary_text:
                region_type = "MIXED_VERSE_AND_PRAKRIT_SANSKRIT"

            region_uncertainty = []
            if primary_ocr and primary_ocr["confidence"] is not None and primary_ocr["confidence"] < 0.70:
                region_uncertainty.append(
                    f"Primary OCR mean confidence is {primary_ocr['confidence']}; verify Kannada diacritics/ottaksharas against image crop."
                )
            if alt_ocr and alt_ocr["text_content"] != primary_text:
                region_uncertainty.append("Alternative OCR recipe produced differing characters; inspect both candidates.")

            tr = TextRegion(
                id=str(uuid.uuid4()),
                reference_page_id=rp.id,
                poem_document_id=poem_doc.id,
                region_type=region_type,
                bbox_json=bbox,
                crop_uri=crop_stored.uri,
                ocr_status="OCR_COMPLETED" if primary_ocr else "OCR_FAILED",
                uncertainty_notes_json=region_uncertainty,
            )
            db.add(tr)
            db.flush()

            # Segment verses cleanly from primary OCR
            segments = _segment_verses_from_ocr(primary_text)
            if not segments:
                segments = [
                    {
                        "verse_number": None,
                        "text": primary_text or "",
                        "uncertainty": "Empty or unreadable OCR output; inspect original image crop.",
                    }
                ]

            # Also segment alternative OCR if present so each verse retains alternative candidate text
            alt_segments = _segment_verses_from_ocr(alt_ocr["text_content"]) if alt_ocr else []
            alt_by_vno = {s["verse_number"]: s["text"] for s in alt_segments if s.get("verse_number")}

            for s_idx, seg in enumerate(segments, start=1):
                raw_txt = seg["text"]
                norm_info = normalize_passage_text(raw_txt) if raw_txt else {"normalized_text": None, "normalization_version": None}
                u_notes = list(region_uncertainty)
                if seg.get("uncertainty"):
                    u_notes.append(seg["uncertainty"])

                verse = PoemVerse(
                    id=str(uuid.uuid4()),
                    poem_document_id=poem_doc.id,
                    reference_document_id=ref_doc.id,
                    reference_page_id=rp.id,
                    text_region_id=tr.id,
                    pdf_page_index=rp.pdf_page_index,
                    printed_page_number=sub_printed_no,
                    verse_number=seg.get("verse_number"),
                    line_reference=f"pdf_p{rp.pdf_page_index}_reg{r_idx}_seg{s_idx}",
                    original_image_region_uri=crop_stored.uri,
                    raw_ocr_text=raw_txt or None,
                    reviewed_kannada_text=None,  # Strictly NULL until human review!
                    normalised_text=norm_info["normalized_text"],
                    normalization_version=norm_info["normalization_version"],
                    transliteration=None,
                    translation=None,
                    active_transcription_version=1,
                    reviewer_status="RAW_OCR_ONLY",
                    uncertainty_notes_json=u_notes,
                    is_synthetic_test=False,
                )
                db.add(verse)
                db.flush()

                if primary_ocr and raw_txt:
                    db.add(
                        PoemTranscription(
                            id=str(uuid.uuid4()),
                            poem_verse_id=verse.id,
                            version_number=1,
                            transcription_kind="RAW_OCR_PRIMARY",
                            text_content=raw_txt,
                            ocr_engine=primary_ocr["ocr_engine"],
                            ocr_version=primary_ocr["ocr_version"],
                            ocr_lang=primary_ocr["ocr_lang"],
                            preprocessing_recipe=primary_ocr["preprocessing_recipe"],
                            confidence=primary_ocr["confidence"],
                            uncertainty_spans_json=primary_ocr["uncertainty_spans"][:15],
                        )
                    )

                if alt_ocr:
                    alt_text = alt_by_vno.get(seg.get("verse_number")) if seg.get("verse_number") else None
                    if not alt_text and s_idx - 1 < len(alt_segments):
                        alt_text = alt_segments[s_idx - 1]["text"]
                    if not alt_text:
                        alt_text = alt_ocr["text_content"][:800]
                    if alt_text:
                        db.add(
                            PoemTranscription(
                                id=str(uuid.uuid4()),
                                poem_verse_id=verse.id,
                                version_number=1,
                                transcription_kind="RAW_OCR_ALTERNATIVE",
                                text_content=alt_text,
                                ocr_engine=alt_ocr["ocr_engine"],
                                ocr_version=alt_ocr["ocr_version"],
                                ocr_lang=alt_ocr["ocr_lang"],
                                preprocessing_recipe=alt_ocr["preprocessing_recipe"],
                                confidence=alt_ocr["confidence"],
                                uncertainty_spans_json=alt_ocr["uncertainty_spans"][:15],
                            )
                        )

                enqueue_graph_projection(
                    db=db,
                    entity_type="PoemVerse",
                    entity_id=verse.id,
                    operation="S4_UPSERT_POEM_VERSE",
                    payload={
                        "id": verse.id,
                        "poem_document_id": poem_doc.id,
                        "reference_page_id": rp.id,
                        "pdf_page_index": rp.pdf_page_index,
                        "printed_page_number": sub_printed_no,
                        "verse_number": verse.verse_number,
                        "reviewer_status": verse.reviewer_status,
                        "text_region_id": tr.id,
                    },
                )

        rp.ocr_status = "POEM_OCR_COMPLETED"

    pdf_doc.close()
    db.commit()
    db.refresh(poem_doc)
    # Create proposed (unconfirmed) matrix-to-poem candidate links where chapter/range evidence exists
    propose_matrix_poem_links(db, ref_doc.id, poem_doc.id)
    return poem_doc


def propose_matrix_poem_links(
    db: Session,
    reference_document_id: str,
    poem_document_id: str,
) -> list[MatrixPoemLink]:
    """Create PROPOSED_AWAITING_REVIEW links between MatrixExemplars and PoemDocument
    ONLY when shared source indicators exist (e.g. same PDF document / Chapter 1 header).

    NEVER marks links as SOURCE_CONFIRMED automatically.
    """
    existing = (
        db.query(MatrixPoemLink)
        .filter(MatrixPoemLink.poem_document_id == poem_document_id)
        .all()
    )
    if existing:
        return existing

    exemplars = (
        db.query(MatrixExemplar)
        .filter(MatrixExemplar.reference_document_id == reference_document_id)
        .order_by(MatrixExemplar.pdf_page_index.asc())
        .all()
    )
    created: list[MatrixPoemLink] = []
    for ex in exemplars:
        header = str((ex.observed_features_json or {}).get("header_snippet") or "")
        # Propose chapter-level link where "ಅಧ್ಯಾಯ 1" or "Chapter 1" or Bandha/Reordered ordinal labels appear
        if (
            "ಅಧ್ಯಾಯ" in header
            or "Chapter" in header
            or ex.layout_classification in ("COLOURED_BANDHA_GRID", "REORDERED_MAPPING_GRID")
        ):
            link = MatrixPoemLink(
                id=str(uuid.uuid4()),
                exemplar_id=ex.id,
                poem_verse_id=None,
                poem_document_id=poem_document_id,
                link_type="CHAPTER_REFERENCE" if ("ಅಧ್ಯಾಯ" in header or "Chapter" in header) else "ORDINAL_LABEL_CANDIDATE",
                confirmation_status="PROPOSED_AWAITING_REVIEW",
                source_evidence_text=(
                    f"Shared PDF reference document (PDF p.{ex.pdf_page_index}, layout={ex.layout_classification}); "
                    f"header snippet: '{header[:100]}'. Relationship requires specialist review before confirmation."
                ),
                pdf_page_index=ex.pdf_page_index,
            )
            db.add(link)
            created.append(link)
    db.commit()
    return created


def review_poem_verse(
    db: Session,
    verse_id: str,
    *,
    reviewer_id: str,
    reviewed_kannada_text: str | None = None,
    transliteration: str | None = None,
    translation: str | None = None,
    verse_number: str | None = None,
    printed_page_number: str | None = None,
    reviewer_status: str = "REVIEWED",
    review_notes: str | None = None,
    uncertainty_notes: list[str] | None = None,
) -> PoemVerse:
    """Apply human transcription review to a PoemVerse while strictly preserving raw_ocr_text
    and appending immutable versioned PoemTranscription records.
    """
    verse = db.query(PoemVerse).filter(PoemVerse.id == verse_id).first()
    if verse is None:
        raise LookupError("PoemVerse not found.")

    old_snap = {
        "active_transcription_version": verse.active_transcription_version,
        "reviewed_kannada_text": verse.reviewed_kannada_text,
        "normalised_text": verse.normalised_text,
        "transliteration": verse.transliteration,
        "translation": verse.translation,
        "verse_number": verse.verse_number,
        "reviewer_status": verse.reviewer_status,
    }

    next_ver = int(verse.active_transcription_version or 1) + 1
    if reviewed_kannada_text is not None:
        verse.reviewed_kannada_text = reviewed_kannada_text
        norm = normalize_passage_text(reviewed_kannada_text)
        verse.normalised_text = norm["normalized_text"]
        verse.normalization_version = norm["normalization_version"]
        db.add(
            PoemTranscription(
                id=str(uuid.uuid4()),
                poem_verse_id=verse.id,
                version_number=next_ver,
                transcription_kind="HUMAN_REVIEWED",
                text_content=reviewed_kannada_text,
                reviewer_id=reviewer_id,
                review_notes=review_notes,
            )
        )
        db.add(
            PoemTranscription(
                id=str(uuid.uuid4()),
                poem_verse_id=verse.id,
                version_number=next_ver,
                transcription_kind="NORMALISED",
                text_content=norm["normalized_text"],
                preprocessing_recipe=norm["normalization_version"],
                reviewer_id=reviewer_id,
            )
        )

    if transliteration is not None:
        verse.transliteration = transliteration
        db.add(
            PoemTranscription(
                id=str(uuid.uuid4()),
                poem_verse_id=verse.id,
                version_number=next_ver,
                transcription_kind="TRANSLITERATION",
                text_content=transliteration,
                reviewer_id=reviewer_id,
                review_notes=review_notes,
            )
        )

    if translation is not None:
        verse.translation = translation
        db.add(
            PoemTranscription(
                id=str(uuid.uuid4()),
                poem_verse_id=verse.id,
                version_number=next_ver,
                transcription_kind="TRANSLATION",
                text_content=translation,
                reviewer_id=reviewer_id,
                review_notes=review_notes,
            )
        )

    if verse_number is not None:
        verse.verse_number = verse_number
    if printed_page_number is not None:
        verse.printed_page_number = printed_page_number
    if uncertainty_notes is not None:
        verse.uncertainty_notes_json = uncertainty_notes

    verse.active_transcription_version = next_ver
    verse.reviewer_status = reviewer_status
    verse.updated_at = datetime.now(timezone.utc)

    db.add(
        ReviewEvent(
            id=str(uuid.uuid4()),
            entity_type="PoemVerse",
            entity_id=verse.id,
            old_json=old_snap,
            new_json={
                "active_transcription_version": verse.active_transcription_version,
                "reviewed_kannada_text": verse.reviewed_kannada_text,
                "transliteration": verse.transliteration,
                "translation": verse.translation,
                "verse_number": verse.verse_number,
                "reviewer_status": verse.reviewer_status,
            },
            reviewer_id=reviewer_id,
            reason=review_notes or f"PoemVerse reviewed -> {reviewer_status}",
        )
    )
    enqueue_graph_projection(
        db=db,
        entity_type="PoemVerse",
        entity_id=verse.id,
        operation="S4_UPSERT_POEM_VERSE",
        payload={
            "id": verse.id,
            "poem_document_id": verse.poem_document_id,
            "reference_page_id": verse.reference_page_id,
            "pdf_page_index": verse.pdf_page_index,
            "printed_page_number": verse.printed_page_number,
            "verse_number": verse.verse_number,
            "reviewer_status": verse.reviewer_status,
            "text_region_id": verse.text_region_id,
        },
    )
    db.commit()
    db.refresh(verse)
    return verse


def search_poems(
    db: Session,
    *,
    query: str,
    poem_document_id: str | None = None,
    verse_number: str | None = None,
    include_raw_ocr: bool = True,
    include_transliteration: bool = True,
    include_translation: bool = True,
    include_synthetic: bool = False,
    limit: int = 20,
) -> dict:
    """Search the source-linked poem corpus distinguishing exact vs near-exact vs partial
    vs transliteration/phonetic vs uncertain matches.

    Rejects trivial 1-2 character generic syllable matches from being labelled EXACT.
    """
    q_clean = (query or "").strip()
    q_norm = normalize_passage_text(q_clean)["normalized_text"] if q_clean else ""

    stmt = db.query(PoemVerse)
    if poem_document_id:
        stmt = stmt.filter(PoemVerse.poem_document_id == poem_document_id)
    if verse_number:
        stmt = stmt.filter(PoemVerse.verse_number == verse_number)
    if not include_synthetic:
        stmt = stmt.filter(PoemVerse.is_synthetic_test.is_(False))

    verses = stmt.order_by(PoemVerse.pdf_page_index.asc(), PoemVerse.id.asc()).all()

    exact_matches: list[dict] = []
    near_and_partial_matches: list[dict] = []

    if not q_clean and verse_number:
        for v in verses[:limit]:
            exact_matches.append(
                {
                    "verse_id": v.id,
                    "poem_document_id": v.poem_document_id,
                    "pdf_page_index": v.pdf_page_index,
                    "printed_page_number": v.printed_page_number,
                    "verse_number": v.verse_number,
                    "match_type": "EXACT",
                    "matched_layer": "verse_number",
                    "similarity_score": 1.0,
                    "is_direct_match": True,
                    "reviewer_status": v.reviewer_status,
                    "reviewed_kannada_text": v.reviewed_kannada_text,
                    "raw_ocr_text": v.raw_ocr_text,
                    "normalised_text": v.normalised_text,
                    "transliteration": v.transliteration,
                    "translation": v.translation,
                    "original_image_region_uri": v.original_image_region_uri,
                }
            )
        return {
            "query": q_clean,
            "verse_number_filter": verse_number,
            "exact_matches": exact_matches,
            "near_and_partial_matches": [],
            "total_verses_searched": len(verses),
        }

    # Fetch alternative transcriptions in one query for efficiency
    v_ids = [v.id for v in verses]
    alt_map: dict[str, list[PoemTranscription]] = {}
    if v_ids:
        for t in (
            db.query(PoemTranscription)
            .filter(
                PoemTranscription.poem_verse_id.in_(v_ids),
                PoemTranscription.transcription_kind == "RAW_OCR_ALTERNATIVE",
            )
            .all()
        ):
            alt_map.setdefault(t.poem_verse_id, []).append(t)

    # Count non-combining base characters so Indic vowel signs/diacritics don't inflate length
    base_char_count = sum(
        1 for ch in q_norm if not ch.isspace() and not unicodedata.category(ch).startswith("M")
    )
    is_generic_short = base_char_count < 4

    for v in verses:
        layers: list[tuple[str, str | None]] = [
            ("reviewed_kannada_text", v.reviewed_kannada_text),
            ("normalised_text", v.normalised_text),
        ]
        if include_raw_ocr:
            layers.append(("raw_ocr_text", v.raw_ocr_text))
            for alt in alt_map.get(v.id, []):
                layers.append(("alternative_ocr", alt.text_content))
        if include_transliteration:
            layers.append(("transliteration", v.transliteration))
        if include_translation:
            layers.append(("translation", v.translation))

        best_entry = None
        best_rank = -1.0
        for layer_name, text in layers:
            if not text:
                continue
            t_norm = normalize_passage_text(text)["normalized_text"]
            q_cmp = q_norm.lower()
            t_cmp = t_norm.lower()

            match_type = "NOT_FOUND"
            sim = 0.0
            direct = False

            if q_cmp and q_cmp in t_cmp:
                if is_generic_short:
                    # Policy: do NOT claim exact match for generic 1-3 char syllable overlap!
                    match_type = "UNCERTAIN"
                    sim = 0.45
                    direct = False
                elif layer_name == "reviewed_kannada_text":
                    match_type = "EXACT"
                    sim = 1.0
                    direct = True
                elif layer_name == "normalised_text":
                    match_type = "EXACT" if v.reviewed_kannada_text else "NEAR_EXACT"
                    sim = 0.96 if v.reviewed_kannada_text else 0.88
                    direct = bool(v.reviewed_kannada_text)
                elif layer_name in ("raw_ocr_text", "alternative_ocr"):
                    match_type = "NEAR_EXACT"
                    sim = 0.82
                    direct = False
                elif layer_name == "transliteration":
                    match_type = "PHONETIC"
                    sim = 0.80
                    direct = False
                else:
                    match_type = "INTERPRETIVE"
                    sim = 0.72
                    direct = False
            elif q_cmp and len(q_cmp) >= 4:
                # Sliding window fuzzy similarity for approximate/partial matches
                sim = SequenceMatcher(None, q_cmp, t_cmp[: max(len(q_cmp) * 4, 240)]).ratio()
                # Check token overlap
                q_toks = set(q_cmp.split())
                t_toks = set(t_cmp.split())
                tok_overlap = len(q_toks & t_toks) / max(len(q_toks), 1)
                eff_sim = max(sim, tok_overlap * 0.85)
                if eff_sim >= 0.78:
                    match_type = "NEAR_EXACT"
                    sim = round(eff_sim, 3)
                elif eff_sim >= 0.42:
                    match_type = "PARTIAL"
                    sim = round(eff_sim, 3)

            if match_type != "NOT_FOUND" and sim > best_rank:
                best_rank = sim
                best_entry = {
                    "verse_id": v.id,
                    "poem_document_id": v.poem_document_id,
                    "pdf_page_index": v.pdf_page_index,
                    "printed_page_number": v.printed_page_number,
                    "verse_number": v.verse_number,
                    "match_type": match_type,
                    "matched_layer": layer_name,
                    "similarity_score": round(sim, 3),
                    "is_direct_match": direct,
                    "generic_short_warning": is_generic_short,
                    "reviewer_status": v.reviewer_status,
                    "reviewed_kannada_text": v.reviewed_kannada_text,
                    "raw_ocr_text": v.raw_ocr_text,
                    "normalised_text": v.normalised_text,
                    "transliteration": v.transliteration,
                    "translation": v.translation,
                    "original_image_region_uri": v.original_image_region_uri,
                }

        if best_entry:
            if best_entry["match_type"] == "EXACT":
                exact_matches.append(best_entry)
            else:
                near_and_partial_matches.append(best_entry)

    exact_matches.sort(key=lambda x: x["similarity_score"], reverse=True)
    near_and_partial_matches.sort(key=lambda x: x["similarity_score"], reverse=True)
    return {
        "query": q_clean,
        "normalised_query": q_norm,
        "generic_short_query_warning": is_generic_short,
        "exact_matches": exact_matches[:limit],
        "near_and_partial_matches": near_and_partial_matches[:limit],
        "total_verses_searched": len(verses),
        "policy_note": "Near, partial, raw-OCR, phonetic, and short-syllable matches are separated from reviewed exact matches and are not proof of decoding.",
    }
