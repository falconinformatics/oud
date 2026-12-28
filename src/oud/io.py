"""Reading master data from Excel, CSV and database files, and writing it back."""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Union

import pandas as pd

PathLike = Union[str, Path]

EXCEL_EXT = {".xlsx", ".xlsm", ".xls"}
CSV_EXT = {".csv", ".txt", ".tsv"}
DB_EXT = {".db", ".sqlite", ".sqlite3"}

# Sheets OUD writes next to the data itself; skipped when a clean file is loaded back.
META_SHEETS = {"rejected", "change log", "issues", "duplicates", "oud manifest", "summary"}
MANIFEST_SHEET = "OUD manifest"
MANIFEST_FILE = "oud_manifest.json"


def _current_name(name: str) -> str:
    """Clean files saved before the rename from SQUID carry the old name; they must load the same way."""
    return re.sub(r"^(_?)squid(?=[ _])", r"\1oud", str(name).strip().lower())


def _current_columns(df: pd.DataFrame) -> pd.DataFrame:
    return df.rename(columns={c: _current_name(c) for c in df.columns if str(c).startswith("_squid_")})


class SourceError(Exception):
    """Raised when an input file cannot be opened or read."""


@dataclass
class SourceData:
    """Raw tables as loaded from one or more input files."""
    path: Optional[Path]
    tables: Dict[str, pd.DataFrame]
    manifest: Dict[str, dict] = field(default_factory=dict)
    paths: List[Path] = field(default_factory=list)          # every input file; ``path`` is set for a single one
    sheets: Dict[str, str] = field(default_factory=dict)     # {table: its own name}, when the file name was added
    left_out: Dict[str, dict] = field(default_factory=dict)  # Stage 1 records of failed tables that were not saved

    def sheet(self, name: str) -> str:
        """The table's name inside its file, which hints at what it holds."""
        return self.sheets.get(name, name)

    def manifest_for(self, name: str, entity: str) -> dict:
        """Stage 1 record of a table. CSV and database names are simplified on saving, so compare them that way."""
        if name in self.manifest:
            return self.manifest[name]
        by_slug = {_slug(k): v for k, v in self.manifest.items()}
        if _slug(name) in by_slug:
            return by_slug[_slug(name)]
        return self.manifest.get(entity, {}) if entity not in self.tables else {}   # else it is that table's

    def __iter__(self):
        return iter(self.tables.items())


def excel_engine(path: Path) -> Optional[str]:
    """The reader for an old binary .xls workbook, whichever pandas version is installed; None lets pandas choose."""
    with open(path, "rb") as f:
        return "xlrd" if f.read(8) == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" and path.suffix.lower() == ".xls" else None


def _read_csv(path: Path) -> pd.DataFrame:
    sep = "\t" if path.suffix.lower() == ".tsv" else None
    last_err = None
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return pd.read_csv(path, dtype=str, keep_default_na=False, sep=sep,
                               engine="python", encoding=enc)
        except UnicodeDecodeError as err:
            last_err = err
    raise SourceError(f"Could not decode {path.name}: {last_err}")


def _drop_empty(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    df = df.loc[:, [c for c in df.columns if c and not c.lower().startswith("unnamed:")]]
    mask = df.apply(lambda r: any(str(v).strip() not in ("", "nan", "None") for v in r), axis=1)
    return df.loc[mask].reset_index(drop=True) if len(df) else df


def load(path: Union[PathLike, Sequence[PathLike]], sheets: Optional[Iterable[str]] = None) -> SourceData:
    """Load every table from an Excel workbook, CSV file or SQLite database, or from a list of them.

    All values are read as text so leading zeros in codes survive.
    """
    if isinstance(path, (list, tuple)):
        return _load_many(path, sheets)
    path = Path(path)
    if not path.exists():
        raise SourceError(f"File not found: {path}")
    ext = path.suffix.lower()
    tables: Dict[str, pd.DataFrame] = {}
    manifest: Dict[str, dict] = {}
    try:
        if ext in EXCEL_EXT:
            book = pd.read_excel(path, sheet_name=None, dtype=str, keep_default_na=False,
                                 engine=excel_engine(path))
            for name, df in book.items():
                if _current_name(name) == MANIFEST_SHEET.lower():
                    manifest = _manifest_from_frame(df)
                    continue
                if name.strip().lower() in META_SHEETS:
                    continue
                tables[name] = df
        elif ext in CSV_EXT:
            tables[path.stem] = _read_csv(path)
            side = next((s for s in (path.with_name(MANIFEST_FILE), path.with_name("squid_manifest.json")) if s.exists()), None)
            if side:
                manifest = json.loads(side.read_text(encoding="utf-8"))
        elif ext in DB_EXT:
            with sqlite3.connect(str(path)) as con:
                names = [r[0] for r in con.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table','view') ORDER BY name")]
                for name in names:
                    df = pd.read_sql_query(f'SELECT * FROM "{name}"', con).astype(object)
                    df = df.where(df.notna(), "").astype(str)
                    if _current_name(name) == "oud_manifest":
                        manifest = _manifest_from_frame(df)
                    elif name.replace("_", " ").lower() not in META_SHEETS:
                        tables[name] = df
        else:
            raise SourceError(f"Unsupported file type {ext!r}. Use Excel, CSV or a SQLite database.")
    except SourceError:
        raise
    except Exception as err:  # corrupt files, locked files, etc.
        raise SourceError(f"Could not open {path.name}: {err}") from err

    if sheets is not None:
        wanted = set(sheets)
        tables = {k: v for k, v in tables.items() if k in wanted}
    tables = {k: _current_columns(_drop_empty(v)) for k, v in tables.items()}
    tables = {k: v for k, v in tables.items() if len(v.columns)}
    if not tables:
        raise SourceError(f"{path.name} contains no readable tables")
    here = {_slug(t) for t in tables}
    left_out = {k: v for k, v in manifest.items() if v.get("checkpoint1_passed") is False and _slug(k) not in here}
    return SourceData(path, tables, manifest, [path], left_out=left_out)


def _load_many(paths: Sequence[PathLike], sheets: Optional[Iterable[str]]) -> SourceData:
    """Load several files as one source. A file that cannot be read stops the load, so none is left out unnoticed."""
    files = list(dict.fromkeys(Path(p).resolve() for p in paths))     # the same file twice is one file
    if not files:
        raise SourceError("No file was given")
    if len(files) == 1:
        return load(files[0], sheets)
    out = SourceData(None, {}, paths=files)
    taken = set()
    for p in files:
        src = load(p, sheets)
        for sheet, df in src.tables.items():
            base = p.stem if p.suffix.lower() in CSV_EXT else f"{p.stem} - {sheet}"
            name, n = base, 1
            while name.lower() in taken:       # files with one name in two folders
                n += 1
                name = f"{base} ({n})"
            taken.add(name.lower())
            out.tables[name], out.sheets[name] = df, sheet
            record = src.manifest_for(sheet, sheet)
            if record:
                out.manifest[name] = record
        # CSV files of one folder share a manifest: name each failed table once, unless its file is loaded too
        place = p.parent if p.suffix.lower() in CSV_EXT else p
        for k, record in src.left_out.items():
            if place == p or not any(f.parent == place and _slug(f.stem) == _slug(k) for f in files):
                out.left_out[f"{place}|{k}"] = record
    return out


def from_frames(frames: Dict[str, pd.DataFrame]) -> SourceData:
    """Wrap in-memory DataFrames (e.g. from a developer's own pipeline)."""
    return SourceData(None, {k: v.astype(object).where(v.notna(), "").astype(str) for k, v in frames.items()})


def _manifest_from_frame(df: pd.DataFrame) -> Dict[str, dict]:
    out: Dict[str, dict] = {}
    for _, row in df.iterrows():
        try:
            out[str(row["entity"])] = json.loads(row["manifest"])
        except (KeyError, ValueError, TypeError):
            continue
    return out


def manifest_frame(manifest: Dict[str, dict]) -> pd.DataFrame:
    return pd.DataFrame([{"entity": k, "manifest": json.dumps(v, default=str)} for k, v in manifest.items()])


def write_tables(tables: Dict[str, pd.DataFrame], path: PathLike, fmt: Optional[str] = None,
                 manifest: Optional[Dict[str, dict]] = None, styled: bool = True) -> list:
    """Write tables as xlsx (one sheet each), csv (one file each, in path's folder) or sqlite.

    Returns the list of files written.
    """
    path = Path(path)
    fmt = (fmt or path.suffix.lstrip(".") or "xlsx").lower()
    path.parent.mkdir(parents=True, exist_ok=True)
    written = []
    if fmt in ("xlsx", "excel"):
        path = path.with_suffix(".xlsx")
        with pd.ExcelWriter(path, engine="openpyxl") as xw:
            for name, df in tables.items():
                _safe(df).to_excel(xw, sheet_name=name[:31], index=False)
            if manifest:
                manifest_frame(manifest).to_excel(xw, sheet_name=MANIFEST_SHEET, index=False)
            if styled:
                for ws in xw.book.worksheets:
                    style_sheet(ws)
        written.append(path)
    elif fmt == "csv":
        folder = path.with_suffix("") if path.suffix else path
        folder.mkdir(parents=True, exist_ok=True)
        for name, df in tables.items():
            p = folder / f"{_slug(name)}.csv"
            _safe(df).to_csv(p, index=False, encoding="utf-8-sig")
            written.append(p)
        if manifest:
            p = folder / MANIFEST_FILE
            p.write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")
            written.append(p)
    elif fmt in ("db", "sqlite", "sqlite3"):
        path = path.with_suffix(".db")
        if path.exists():
            path.unlink()
        with sqlite3.connect(str(path)) as con:
            for name, df in tables.items():
                _safe(df).astype(object).where(df.notna(), None).to_sql(_slug(name), con, index=False)
            if manifest:
                manifest_frame(manifest).to_sql("oud_manifest", con, index=False)
        written.append(path)
    else:
        raise ValueError(f"Unknown output format {fmt!r}; use xlsx, csv or db")
    return written


def _safe(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for c in out.columns:
        if out[c].dtype == object:
            out[c] = out[c].map(lambda v: v if not isinstance(v, (list, dict, set)) else json.dumps(list(v) if isinstance(v, set) else v))
    return out


def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").lower() or "table"


def table_key(entity: str, name: str, used: Iterable[str]) -> str:
    """Name for a second table of one entity: valid and distinct as Excel sheet, CSV file and database table."""
    import re
    base = re.sub(r"[\[\]:*?/\\']", "_", f"{entity}_{name}")
    taken = {_slug(u) for u in used}
    key, n = base[:31].strip(), 1
    while _slug(key) in taken:
        n += 1
        key = f"{base[:30 - len(str(n))].strip()}_{n}"
    return key


def style_sheet(ws) -> None:
    """Bold, filled header row, frozen panes, auto-filter and fitted column widths."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    if ws.max_row < 1:
        return
    fill = PatternFill("solid", fgColor="1F3A5F")
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = fill
        cell.alignment = Alignment(vertical="center")
    ws.freeze_panes = "A2"
    if ws.max_column and ws.max_row > 1:
        ws.auto_filter.ref = ws.dimensions
    for idx, col in enumerate(ws.iter_cols(min_row=1, max_row=min(ws.max_row, 500)), start=1):
        width = max((len(str(c.value)) for c in col if c.value is not None), default=8)
        ws.column_dimensions[get_column_letter(idx)].width = min(max(10, width + 2), 60)
