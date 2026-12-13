# Matrix Reference & Exemplar Registry (69-Page Supplied PDF)

## 1. Preserved Primary Reference Source
- **File:** `data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf` (upload alias `sorted_by_page_number.pdf`)
- **SHA-256:** `44f67b073094d200678dae1df4dd93eadfd7bead0524fb6bca7faddea6fdf023`
- **Size:** `9,268,190` bytes · **Pages:** `69` (Adhyaya 1, printed pages `- 38 -` through `- 108 -`)
- **MinIO Storage:** Stored unchanged and immutable in `sb-originals`; page PNGs, upright processed PNGs, thumbnails, and visual annotation overlays stored in `sb-derived`.

## 2. Observed Visual Categories
1. **Symbol Reference Table (PDF p. 1, printed `- 38 -`):** `64 ಸಂಖ್ಯೆಗಳಲ್ಲಿ ಅಕ್ಷರಗಳು` (1–64 numerical-to-Kannada-akṣara table; awaiting specialist transcription and verification).
2. **Matrix & Diagram Pages (PDF pp. 2–65, printed `- 39 -` to `- 102 -`):** Repeating 7-page Cakra cycle across Adhyaya 1 Puṭa 1–9 comprising numerical grids, Kannada character grids, coordinate-letter pair spreads, coloured Bandha path diagrams with external labels (`1s..125s`, `Chapter 1` legend box), and reordered coordinate/composition spreads with yellow interior highlights.
3. **Columnar Character Arrangement (PDF p. 66, printed `- 103 -`):** Tall narrow multi-column character sheet with yellow/orange highlight bands (held in the `ambiguous_uncertain` gold split).
4. **Kannada Verse & Explanatory Pages (PDF pp. 67–69, printed `- 104 -` to `- 108 -`):** Numbered Kannada verses (`|| 1 ||`..`|| 125 ||`) plus Prakrit and Sanskrit sections.

## 3. Strict Research-Integrity Policy
- **Dimensions:** `detected_rows` / `detected_cols` are computed via OpenCV morphological projections; `verified_rows` / `verified_cols` remain `NULL` until human review in `/reference-pdf`.
- **Visual Annotations (`542` detected):** Every yellow boundary band, highlighted cell, chromatic edge cell, and diagonal line is stored with pixel/HSV evidence and explicitly marked `UNRESOLVED` until source-backed review confirms its semantics.
- **Exemplar Comparison:** `compare_matrix_to_exemplars()` returns per-dimension similarity scores with `confirmation_required = True` and never auto-assigns decoding rules.
