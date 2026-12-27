"""Data Readiness Reports and the validation report (PDF + Excel)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from . import __version__
from .checkpoints import CheckpointResult, held_labels
from .clean import CleanResult
from .io import PathLike, style_sheet


def _all_checkpoints(clean: Optional[CleanResult], conv) -> List[CheckpointResult]:
    cps: List[CheckpointResult] = []
    if clean is not None:
        cps += clean.checkpoints
    if conv is not None:
        cps += [cp for cp in conv.checkpoints if clean is None or cp.number > 1]    # else listed above
    return cps


def summary_frame(clean: Optional[CleanResult], conv=None) -> pd.DataFrame:
    rows = []
    entities = []
    if clean is not None:
        entities = list(clean.tables)
    if conv is not None:
        entities += [e for e in conv.tables if e not in entities]
    for e in entities:
        t = clean.tables.get(e) if clean is not None else None
        c = conv.tables.get(e) if conv is not None else None
        m = (t.manifest if t else None) or (c.manifest if c else {}) or {}
        label = t.checkpoint1.entity if t else c.checkpoint2.entity.rsplit(" -> ", 1)[0]
        ready = t.readiness if t else None
        rows.append({
            "entity": label,
            "source rows": m.get("raw_rows"),
            "clean rows": m.get("clean_rows", len(c.source) if c else None),
            "held back": m.get("rejected_rows"),
            "merged": m.get("merged_rows"),
            "exact duplicates removed": m.get("exact_duplicates_removed"),
            "score before": m.get("score_before"),
            "score after": m.get("score_after"),
            "grade": t.score_after.get("grade") if t else None,
            "target": f"{conv.target.label}: {c.target_entity.target_name}" if c else None,
            "output rows": len(c.output) if c else None,
            "checkpoint 1": _status(t.checkpoint1 if t else None, m.get("checkpoint1_passed")),
            "checkpoint 2": _status(c.checkpoint2 if c else None),
            "checkpoint 3": _status(c.checkpoint3 if c else None),
            "in ERP files": ("YES" if e in conv.ready else "NO") if conv is not None else None,
            "ready to load": ("YES" if ready["ready"] else "NO") if ready else None,
        })
    if clean is None and conv is not None:
        rows += [{"entity": cp.entity, "checkpoint 1": "FAILED", "checkpoint 2": "-", "checkpoint 3": "-",
                  "in ERP files": "NO"} for cp in conv.not_converted.values()]
    return pd.DataFrame(rows)


def _status(cp: Optional[CheckpointResult], fallback=None) -> str:
    if cp is None:
        if fallback is True:
            return "PASSED (Stage 1 file)"
        return "-"
    return "PASSED" if cp.passed else "FAILED"


def readiness_frame(clean: Optional[CleanResult], conv=None) -> pd.DataFrame:
    rows = []
    if clean is not None:
        for e, t in clean.tables.items():
            r = t.readiness
            rows.append({"entity": t.checkpoint1.entity, "ready": "YES" if r["ready"] else "NO",
                         "why not": "; ".join(r["reasons"]) or "-", "notes": "; ".join(r["notes"]) or "-"})
    if conv is not None:
        if clean is None:
            rows += [{"entity": cp.entity, "ready": "NO", "notes": "-",
                      "why not": "; ".join(f"{ch.name}: {ch.detail}" for ch in cp.failures)}
                     for cp in conv.not_converted.values()]
        for e, c in conv.tables.items():
            blockers = [f"{ch.name}: {ch.detail}" for cp in (c.checkpoint2, c.checkpoint3) if cp for ch in cp.failures]
            warns = [f"{ch.name}: {ch.detail}" for cp in (c.checkpoint2, c.checkpoint3) if cp for ch in cp.warnings]
            rows.append({"entity": f"{c.checkpoint2.entity.rsplit(' -> ', 1)[0]} -> {conv.target.label}",
                         "ready": "YES" if not blockers and c.checkpoint3 is not None else ("NO" if blockers else "PENDING FINAL CHECK"),
                         "why not": "; ".join(blockers) or "-", "notes": "; ".join(warns + c.notes) or "-"})
    return pd.DataFrame(rows, columns=["entity", "ready", "why not", "notes"])


def checkpoints_frame(clean: Optional[CleanResult], conv=None) -> pd.DataFrame:
    rows = []
    for cp in _all_checkpoints(clean, conv):
        rows += cp.to_rows()
    return pd.DataFrame(rows, columns=["checkpoint", "entity", "check", "status", "detail", "at"])


def write_excel_report(path: PathLike, clean: Optional[CleanResult] = None, conv=None) -> Path:
    path = Path(path).with_suffix(".xlsx")
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        _header(clean, conv).to_excel(xw, sheet_name="Report", index=False)
        summary_frame(clean, conv).to_excel(xw, sheet_name="Summary", index=False)
        readiness_frame(clean, conv).to_excel(xw, sheet_name="Readiness", index=False)
        checkpoints_frame(clean, conv).to_excel(xw, sheet_name="Checkpoints", index=False)
        if clean is not None:
            issues = pd.concat([t.issues.assign(entity=t.schema.label) for t in clean.tables.values()], ignore_index=True)
            issues.to_excel(xw, sheet_name="Issues", index=False)
            comp = []
            for t in clean.tables.values():
                for f, rate in t.completeness_after["field_fill_rate"].items():
                    comp.append({"entity": t.schema.label, "field": f,
                                 "mandatory": f in t.schema.mandatory, "fill rate": round(rate, 4)})
            pd.DataFrame(comp).to_excel(xw, sheet_name="Completeness", index=False)
            prof = pd.concat([t.profile_before.assign(entity=t.schema.label) for t in clean.tables.values()], ignore_index=True)
            prof.to_excel(xw, sheet_name="Source profile", index=False)
        for ws in xw.book.worksheets:
            style_sheet(ws)
    return path


def _header(clean, conv) -> pd.DataFrame:
    rows = [("Generated", datetime.now().strftime("%Y-%m-%d %H:%M")), ("Squid version", __version__)]
    if clean is not None and clean.source is not None and clean.source.paths:
        rows.append(("Source file" if len(clean.source.paths) == 1 else "Source files",
                     ", ".join(p.name for p in clean.source.paths)))
    if conv is not None:
        rows.append(("Target ERP", conv.target.label))
        rows.append(("Migration status", "MIGRATED" if conv.migrated else
                     "PARTLY MIGRATED" if conv.partly_migrated else "NOT MIGRATED"))
        if conv.held_back:
            rows.append(("Tables held back, not in the ERP files", ", ".join(held_labels(conv.held_back))))
        if conv.fingerprint:
            rows.append(("Output fingerprint (SHA-256)", conv.fingerprint))
    return pd.DataFrame(rows, columns=["item", "value"])


def write_pdf_report(path: PathLike, clean: Optional[CleanResult] = None, conv=None) -> Path:
    """Validation report as PDF: proof of what was checked."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    path = Path(path).with_suffix(".pdf")
    path.parent.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=styles["BodyText"], fontSize=7.5, leading=9)
    head = ParagraphStyle("head", parent=small, textColor=colors.white, fontName="Helvetica-Bold")
    doc = SimpleDocTemplate(str(path), pagesize=landscape(A4), leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm, title="Squid validation report")
    story = [Paragraph("SQUID validation report", styles["Title"])]

    def table(df: pd.DataFrame, widths=None, status_col: Optional[str] = None):
        if df.empty:
            return Paragraph("None.", small)
        data = [[Paragraph(str(c), head) for c in df.columns]]
        for _, r in df.iterrows():
            data.append([Paragraph(_esc(v), small) for v in r])
        t = Table(data, colWidths=widths, repeatRows=1)
        st = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")),
              ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#B8C2CC")),
              ("VALIGN", (0, 0), (-1, -1), "TOP")]
        if status_col and status_col in df.columns:
            ci = list(df.columns).index(status_col)
            palette = {"PASS": "#DFF3E4", "PASSED": "#DFF3E4", "FAIL": "#FADBD8", "FAILED": "#FADBD8",
                       "WARN": "#FFF4D6", "YES": "#DFF3E4", "NO": "#FADBD8"}
            for i, v in enumerate(df[status_col], start=1):
                if str(v) in palette:
                    st.append(("BACKGROUND", (ci, i), (ci, i), colors.HexColor(palette[str(v)])))
        t.setStyle(TableStyle(st))
        return t

    story += [table(_header(clean, conv), [70 * mm, 190 * mm]), Spacer(1, 6 * mm)]
    story += [Paragraph("Summary", styles["Heading2"]), table(summary_frame(clean, conv).dropna(axis=1, how="all"))]
    story += [Spacer(1, 4 * mm), Paragraph("Data readiness", styles["Heading2"]),
              table(readiness_frame(clean, conv), [55 * mm, 22 * mm, 90 * mm, 100 * mm], "ready")]
    story += [Spacer(1, 4 * mm), Paragraph("Validation checkpoints", styles["Heading2"]),
              table(checkpoints_frame(clean, conv).drop(columns=["at"]),
                    [32 * mm, 55 * mm, 50 * mm, 16 * mm, 115 * mm], "status")]
    if clean is not None:
        issues = pd.concat([t.issues.assign(entity=t.schema.label) for t in clean.tables.values()], ignore_index=True)
        if len(issues):
            agg = (issues.groupby(["entity", "severity", "rule"]).size().reset_index(name="count")
                   .sort_values(["severity", "count"], ascending=[True, False]))
            story += [Spacer(1, 4 * mm), Paragraph("Issues found in source data", styles["Heading2"]),
                      table(agg, [60 * mm, 25 * mm, 60 * mm, 20 * mm])]
    story.append(Spacer(1, 6 * mm))
    story.append(Paragraph("Processed entirely on this machine. No data left the client's infrastructure.", small))
    doc.build(story)
    return path


def _esc(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    return str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
