"""Download step: ERP-ready Excel/CSV files, validation report, and an archive of everything."""
from __future__ import annotations

import re
import shutil
import subprocess
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from .checkpoints import CheckpointError
from .io import PathLike, style_sheet, write_tables
from .reports import write_excel_report, write_pdf_report


def tables_to_load(conv) -> Dict[str, object]:
    """The tables that may be written for the ERP. A table that failed a checkpoint never is."""
    if not conv.ready and conv.held_back:
        raise CheckpointError(next(iter(conv.held_back.values())))
    return conv.ready


def _sheet_names(conv) -> Dict[str, str]:
    names, used = {}, set()
    counts = pd.Series([t.target_entity.target_name for t in tables_to_load(conv).values()]).value_counts()
    for e, t in tables_to_load(conv).items():
        base = t.target_entity.target_name
        name = f"{base} ({t.entity})" if counts[base] > 1 else base
        name = re.sub(r"[\[\]:*?/\\]", "-", name)[:31]
        while name in used:
            name = name[:29] + str(len(used))
        used.add(name)
        names[e] = name
    return names


def csv_names(conv) -> Dict[str, str]:
    """A distinct CSV file name per table, also when two sheets hold the same entity."""
    names, used = {}, set()
    for e, t in tables_to_load(conv).items():
        base = f"{conv.target.code}_{t.target_entity.file_stem or e}"
        name = base
        if name.lower() in used:
            sheet = re.sub(r"[^A-Za-z0-9]+", "_", e[len(t.entity):]).strip("_")
            name, n = f"{base}_{sheet}" if sheet else f"{base}_2", 2
            stem = name
            while name.lower() in used:
                n += 1
                name = f"{stem}_{n}"
        used.add(name.lower())
        names[e] = f"{name}.csv"
    return names


def find_rar() -> Optional[str]:
    """Locate a RAR command-line tool (WinRAR's rar.exe). RAR is proprietary: Python cannot write it."""
    for cand in ("rar", "Rar.exe"):
        p = shutil.which(cand)
        if p:
            return p
    for p in (r"C:\Program Files\WinRAR\Rar.exe", r"C:\Program Files (x86)\WinRAR\Rar.exe"):
        if Path(p).exists():
            return p
    return None


def write_erp_excel(conv, path: PathLike) -> Path:
    """One workbook, one sheet per ERP entity, formatted for loading into the ERP."""
    path = Path(path).with_suffix(".xlsx")
    path.parent.mkdir(parents=True, exist_ok=True)
    names = _sheet_names(conv)
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for e, t in tables_to_load(conv).items():
            t.output.to_excel(xw, sheet_name=names[e], index=False)
        for ws in xw.book.worksheets:
            style_sheet(ws)
    return path


def export_all(conv, folder: PathLike, clean=None, bundle: bool = True, archive: str = "auto",
               csv: bool = True) -> Dict[str, object]:
    """Write every downloadable file into ``folder``.

    Tables that failed a checkpoint are left out of the data files and listed in the reports.

    archive: "auto" (RAR if WinRAR is installed, otherwise ZIP), "rar", "zip" or "none".
    Returns a dict describing what was written.
    """
    clean = clean if clean is not None else conv.clean_result
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    tag = conv.target.code
    files: List[Path] = []

    erp_xlsx = write_erp_excel(conv, folder / f"{tag}_import_{stamp}.xlsx")
    files.append(erp_xlsx)
    csv_files = []
    if csv:
        names = csv_names(conv)
        for e, t in tables_to_load(conv).items():
            p = folder / names[e]
            t.output.to_csv(p, index=False, encoding="utf-8-sig")
            csv_files.append(p)
        files += csv_files
    clean_tables = {e: t.source for e, t in tables_to_load(conv).items()}
    files += write_tables(clean_tables, folder / f"clean_dataset_{stamp}.xlsx", "xlsx")
    pdf = write_pdf_report(folder / f"validation_report_{stamp}.pdf", clean, conv)
    rep_xlsx = write_excel_report(folder / f"validation_report_{stamp}.xlsx", clean, conv)
    files += [pdf, rep_xlsx]

    result = {"folder": folder, "erp_excel": erp_xlsx, "csv": csv_files, "pdf_report": pdf,
              "excel_report": rep_xlsx, "files": files, "archive": None}
    if bundle and archive != "none":
        result["archive"] = make_archive(files, folder / f"squid_{tag}_{stamp}", archive)
    return result


def make_archive(files: List[Path], base: Path, kind: str = "auto") -> Path:
    rar = find_rar() if kind in ("auto", "rar") else None
    if kind == "rar" and not rar:
        raise RuntimeError("RAR archive requested but WinRAR (rar.exe) is not installed; use ZIP instead")
    if rar:
        target = base.with_suffix(".rar")
        if target.exists():
            target.unlink()
        subprocess.run([rar, "a", "-ep", "-idq", str(target)] + [str(f) for f in files], check=True)
        return target
    target = base.with_suffix(".zip")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            zf.write(f, arcname=Path(f).name)
    return target
