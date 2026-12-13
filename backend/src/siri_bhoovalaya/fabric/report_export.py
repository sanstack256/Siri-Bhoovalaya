"""Stage 5 Reproducible Research Report Exporters (Section 19):
- Printable Scholarly HTML Export
- Multi-Page Archival PDF Export (via PyMuPDF fitz.Story)
- Machine-Readable Provenance JSON Export
"""

from datetime import datetime, timezone
import html
import io
import json
import fitz

from siri_bhoovalaya import __version__
from siri_bhoovalaya.db.stage4_models import ResearchReport
from siri_bhoovalaya.fabric.resolver import get_git_commit_sha
from siri_bhoovalaya.graph.schema import get_schema_version


def build_provenance_bundle(report: ResearchReport, provenance_chain: dict | None = None) -> dict:
    """Section 19.10 — Full machine-readable provenance & reproducibility manifest."""
    sections = report.sections_json or {}
    return {
        "schema": "siri-bhoovalaya-research-report-v1",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "software_version": __version__,
        "code_commit": get_git_commit_sha(),
        "graph_schema_version": get_schema_version(),
        "cache_policy_versions": {
            "bandha_path_cache": "v1",
            "historical_retrieval_cache": "s5-ret-v1",
            "decode_memory_cache": "s5-dec-v1",
        },
        "report_metadata": {
            "report_id": report.id,
            "workflow_id": report.workflow_id,
            "version_number": report.version_number,
            "report_hash": report.report_hash,
            "storage_uri": report.storage_uri,
            "created_at": report.created_at.isoformat() if report.created_at else None,
        },
        "provenance_chain": provenance_chain,
        "sections": sections,
    }


def render_report_html(report: ResearchReport, provenance_chain: dict | None = None) -> str:
    """Render an immutable 27-section Research Report into clean, self-contained HTML."""
    bundle = build_provenance_bundle(report, provenance_chain)
    sections = bundle["sections"]
    q_title = html.escape(str(sections.get("01_research_question") or "Research Report"))

    blocks = []
    for key in sorted(sections.keys()):
        val = sections[key]
        pretty = html.escape(val if isinstance(val, str) else json.dumps(val, ensure_ascii=False, indent=2))
        label = html.escape(key.replace("_", " ").title())
        blocks.append(
            f"<section class='sec'><h2>{label}</h2><pre>{pretty}</pre></section>"
        )

    manifest_pretty = html.escape(
        json.dumps(
            {
                "report_id": report.id,
                "workflow_id": report.workflow_id,
                "version_number": report.version_number,
                "report_hash": report.report_hash,
                "software_version": bundle["software_version"],
                "code_commit": bundle["code_commit"],
                "graph_schema_version": bundle["graph_schema_version"],
                "exported_at": bundle["exported_at"],
            },
            indent=2,
        )
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Siri Bhoovalaya Research Report v{report.version_number} — {q_title}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Inter', sans-serif; background: #F6F5F1; color: #252735; margin: 32px; line-height: 1.5; }}
    header {{ background: #FFFFFF; border: 1px solid #E5E3DC; border-top: 4px solid #454A80; border-radius: 8px; padding: 20px; margin-bottom: 24px; }}
    h1 {{ font-size: 22px; margin: 0 0 8px 0; color: #30365F; }}
    .meta {{ font-family: monospace; font-size: 11px; color: #747581; }}
    .sec {{ background: #FFFFFF; border: 1px solid #E5E3DC; border-radius: 8px; padding: 14px 18px; margin-bottom: 14px; page-break-inside: avoid; }}
    h2 {{ font-size: 14px; margin: 0 0 8px 0; color: #454A80; text-transform: uppercase; letter-spacing: 0.03em; }}
    pre {{ background: #EFEEE9; border: 1px solid #E5E3DC; border-radius: 6px; padding: 10px; font-size: 11px; white-space: pre-wrap; word-break: break-word; margin: 0; }}
  </style>
</head>
<body>
  <header>
    <h1>Siri Bhoovalaya Intelligence System — Traceable Research Report (v{report.version_number})</h1>
    <div><strong>Research Question:</strong> {q_title}</div>
    <div class="meta">Report ID: {html.escape(report.id)} | Workflow: {html.escape(report.workflow_id)} | SHA-256: {html.escape(report.report_hash)}</div>
  </header>
  <section class="sec">
    <h2>Reproducibility & Provenance Manifest</h2>
    <pre>{manifest_pretty}</pre>
  </section>
  {''.join(blocks)}
</body>
</html>"""


def render_report_pdf(report: ResearchReport, provenance_chain: dict | None = None) -> bytes:
    """Render an immutable 27-section Research Report into a multi-page archival PDF via PyMuPDF."""
    html_str = render_report_html(report, provenance_chain)
    story = fitz.Story(html=html_str)
    mediabox = fitz.paper_rect("a4")
    where = mediabox + (36, 36, -36, -36)
    buf = io.BytesIO()
    writer = fitz.DocumentWriter(buf)
    more = 1
    page_guard = 0
    while more and page_guard < 60:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
        page_guard += 1
    writer.close()
    return buf.getvalue()
