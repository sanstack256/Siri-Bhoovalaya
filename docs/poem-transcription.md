# Kannada Poem Digitisation & Transcription Guide

## 1. Source Pages & Automatic 2-Up Splitting
`backend/src/siri_bhoovalaya/stage4/poem_corpus.py` processes the Kannada verse pages of the supplied 69-page PDF (PDF pages `67`, `68`, and `69`, printed pages `- 104 -` through `- 108 -`), applying recorded orientation correction and automatic horizontal gutter splitting on vertically stacked 2-up facing pages (pp. 67 and 68).

## 2. Strict Separation of Text Layers
For every `PoemVerse`, the system stores and never conflates:
1. **Original Image Crop** (`original_image_region_uri` in MinIO `sb-derived`)
2. **Primary Raw OCR** (`RAW_OCR_PRIMARY`: Tesseract `kan+eng`, 2x upscale + CLAHE + Otsu, `--psm 6`)
3. **Alternative Raw OCR** (`RAW_OCR_ALTERNATIVE`: Tesseract `kan`, 2x upscale + median denoise + adaptive Gaussian, `--psm 4`)
4. **Human-Reviewed Kannada Text** (`reviewed_kannada_text`, appended as immutable `HUMAN_REVIEWED` version in `poem_transcriptions` — `raw_ocr_text` is NEVER overwritten!)
5. **Versioned Normalised Text** (`norm-v1.0`, Unicode NFC + whitespace collapse)
6. **Transliteration** (stored separately)
7. **Translation** (stored separately)

## 3. Search Rigor (`/api/v1/poems/search` & `/poems`)
- Searches reviewed Kannada, normalized text, raw/alternative OCR, transliteration, and translation independently.
- Separates `EXACT` (human-reviewed Kannada, `>= 4` non-combining base characters) from `NEAR_EXACT`, `PARTIAL`, `PHONETIC`, `INTERPRETIVE`, `UNCERTAIN`, and `NOT_FOUND`.
- Counts Indic non-combining base characters (`not unicodedata.category(c).startswith("M")`) so short 1–3 syllable queries cannot falsely match as `EXACT`.
