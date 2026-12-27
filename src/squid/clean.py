"""Stage 1 - Clean: upload -> clean (Checkpoint 1) -> output a finite, validated dataset."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Union

import pandas as pd

from .checkpoints import CheckpointResult
from .classification import classify
from .duplicates import find_duplicates, merge_key_duplicates
from .io import PathLike, SourceData, load, table_key, write_tables
from .schemas import BLOCKED_HEADERS, EntitySchema, detect_entity, get_schema, norm_header, posting_type_columns
from .scoring import dataset_score, profile, record_scores
from .standardize import account_detail, is_blank, read_blocked, standardize_frame, weights_to_kg
from .validation import completeness, validate

# Mandatory fields Squid can derive when the source has no such column.
DERIVABLE = {"coa": {"account_type"}}
CHANGE_COLUMNS = ["_squid_row", "field", "before", "after", "step"]
TOTAL_TOLERANCE = 0.01


@dataclass
class CleanOptions:
    home_country: Optional[str] = None          # ISO-2; classifies parties as DOMESTIC/FOREIGN
    fuzzy_threshold: float = 0.88               # name similarity for duplicate flags
    min_ready_score: float = 80.0               # readiness threshold for the clean dataset
    merge_key_duplicates: bool = True
    entities: Dict[str, str] = field(default_factory=dict)       # {table: entity} overrides
    column_maps: Dict[str, Dict[str, str]] = field(default_factory=dict)  # {table: {src: field}}
    category_rules: Optional[Dict[str, List[str]]] = None
    coa_digit_rules: Optional[Dict[str, str]] = None


@dataclass
class CleanTable:
    entity: str
    source_name: str
    schema: EntitySchema
    column_map: Dict[str, str]
    unmapped_columns: List[str]
    raw: pd.DataFrame
    clean: pd.DataFrame
    rejected: pd.DataFrame
    issues: pd.DataFrame
    duplicates: pd.DataFrame
    changes: pd.DataFrame
    profile_before: pd.DataFrame
    score_before: Dict[str, float]
    score_after: Dict[str, float]
    completeness_after: Dict[str, object]
    checkpoint1: CheckpointResult
    manifest: Dict[str, object]
    readiness: Dict[str, object]

    @property
    def passed(self) -> bool:
        return self.checkpoint1.passed

    def output_frame(self, lineage: bool = True) -> pd.DataFrame:
        cols = [c for c in self.schema.field_names if c in self.clean.columns]
        cols += [c for c in self.clean.columns if c not in cols and (lineage or not c.startswith("_squid"))
                 and not c.startswith("_squid_reasons")]
        return self.clean[cols]


@dataclass
class CleanResult:
    source: Optional[SourceData]
    tables: Dict[str, CleanTable]
    skipped: Dict[str, str] = field(default_factory=dict)   # table -> reason

    @property
    def passed(self) -> bool:
        return bool(self.tables) and all(t.passed for t in self.tables.values())

    @property
    def held_back(self) -> Dict[str, CheckpointResult]:
        """Tables that failed Checkpoint 1. They stay behind; the others can still be converted."""
        return {e: t.checkpoint1 for e, t in self.tables.items() if not t.passed}

    @property
    def usable(self) -> bool:
        """At least one table can go on to Stage 2."""
        return any(t.passed for t in self.tables.values())

    @property
    def checkpoints(self) -> List[CheckpointResult]:
        return [t.checkpoint1 for t in self.tables.values()]

    @property
    def manifest(self) -> Dict[str, dict]:
        return {e: t.manifest for e, t in self.tables.items()}

    def __getitem__(self, entity: str) -> CleanTable:
        return self.tables[entity]

    def summary(self) -> str:
        lines = []
        for e, t in self.tables.items():
            m = t.manifest
            lines.append(f"{t.schema.label} ({t.source_name}): {m['raw_rows']} rows in -> {m['clean_rows']} clean, "
                         f"{m['rejected_rows']} held back, {m['merged_rows']} merged, {m['exact_duplicates_removed']} "
                         f"exact duplicates removed | score {t.score_before['overall']} -> {t.score_after['overall']} "
                         f"({t.score_after['grade']})")
            lines.append(t.checkpoint1.summary())
        for name, why in self.skipped.items():
            lines.append(f"Skipped table {name!r}: {why}")
        return "\n".join(lines)

    def save(self, path: PathLike, fmt: Optional[str] = None, include_audit: bool = True,
             only_passed: bool = False) -> list:
        """Write the clean dataset (xlsx / csv / db). Audit sheets go alongside when include_audit.

        ``only_passed`` leaves out tables that failed Checkpoint 1. The manifest still names them, so
        Stage 2 reports them as held back.
        """
        tables: Dict[str, pd.DataFrame] = {}
        for e, t in self.tables.items():
            if t.passed or not only_passed:
                tables[e] = t.output_frame()
        if include_audit:
            rej = [t.rejected.assign(entity=e) for e, t in self.tables.items() if len(t.rejected)]
            if rej:
                tables["Rejected"] = pd.concat(rej, ignore_index=True)
            for label, attr in (("Issues", "issues"), ("Duplicates", "duplicates"), ("Change log", "changes")):
                parts = [getattr(t, attr).assign(entity=e) for e, t in self.tables.items() if len(getattr(t, attr))]
                if parts:
                    tables[label] = pd.concat(parts, ignore_index=True)
        fmt = (fmt or Path(path).suffix.lstrip(".") or "xlsx").lower()
        return write_tables(tables, path, fmt, manifest=self.manifest)


def _numeric_totals(df: pd.DataFrame, schema: EntitySchema) -> Dict[str, float]:
    totals = {}
    for f in schema.numeric:
        if f in df.columns:
            totals[f] = round(float(sum(v for v in df[f] if isinstance(v, (int, float)) and not is_blank(v))), 6)
    return totals


def _unreadable(df: pd.DataFrame, field: str) -> int:
    return int(sum(1 for v in df[field] if not is_blank(v) and not isinstance(v, (int, float))))


def _check_totals(cp1: CheckpointResult, schema: EntitySchema, source: pd.DataFrame, clean: pd.DataFrame,
                  totals: Dict[str, Dict[str, float]]) -> None:
    """Tie every numeric column back to the original file, so no amount can vanish unnoticed."""
    for f, src in totals["source"].items():
        kept, held, dup = (totals[k].get(f, 0.0) for k in ("clean", "rejected", "duplicates"))
        bad = _unreadable(source, f)
        cp1.add(f"Source total accounted for: {f}", abs(src - kept - held - dup) <= TOTAL_TOLERANCE,
                f"source {src:,.2f} = clean {kept:,.2f} + held back {held:,.2f} + duplicates {dup:,.2f}"
                + (f"; {bad} unreadable value(s) held back" if bad else ""))
    f = "opening_balance"
    if schema.name != "coa" or f not in totals["source"]:
        return
    src, kept, bad = totals["source"][f], totals["clean"].get(f, 0.0), _unreadable(source, f)
    if bad:
        cp1.add("Opening balances complete", False, f"{bad} opening balance(s) could not be read; correct them at source")
    elif abs(src) <= TOTAL_TOLERANCE:     # a balanced ledger must still balance after cleaning
        ok = abs(kept) <= TOTAL_TOLERANCE
        cp1.add("Opening balances still balance", ok, "debits equal credits in the source and in the clean data" if ok else
                f"the source balances to zero but the clean data is out by {kept:,.2f}; "
                "fix the accounts that were held back or removed")
    else:
        cp1.add("Opening balances add to zero", False,
                f"the source is out of balance by {src:,.2f} and the clean data by {kept:,.2f}; "
                "review before posting the opening journal", "warning")


def clean_table(raw_df: pd.DataFrame, source_name: str, entity: Optional[str] = None,
                options: Optional[CleanOptions] = None) -> Union[CleanTable, str]:
    """Clean one table. Returns a CleanTable, or a string reason if the table is not master data."""
    opt = options or CleanOptions()
    entity = entity or opt.entities.get(source_name)
    if entity is None:
        entity, _ = detect_entity(raw_df.columns, source_name)
        if entity is None:
            return "could not recognise the master data type from its columns"
    schema = get_schema(entity)
    cp1 = CheckpointResult(1, "Source check", schema.label)
    cp1.add("File opens", True, f"table {source_name!r} read with {len(raw_df.columns)} columns", "info")

    overrides = dict(opt.column_maps.get(source_name) or {})
    derivable = DERIVABLE.get(entity, set())
    if entity == "coa":
        found = {c: f for c, f in posting_type_columns(raw_df).items() if c not in overrides}
        if "posting_type" not in overrides.values():
            overrides.update(found)
        if "posting_type" in overrides.values():
            derivable = set()       # such a chart has its own number ranges, so types are not guessed from them
    mapping = schema.map_columns(list(raw_df.columns), overrides)
    unmapped = [c for c in raw_df.columns if c not in mapping]
    mapped_fields = set(mapping.values())
    missing = [f for f in schema.mandatory if f not in mapped_fields and f not in derivable]
    cp1.add("Required columns present", not missing,
            "all mandatory columns found" if not missing else f"missing mandatory columns: {', '.join(missing)}")
    cp1.add("Column mapping", True, "; ".join(f"{s} -> {d}" for s, d in mapping.items()), "info")
    if unmapped:
        cp1.add("Unmapped source columns", False,
                f"kept as src_* columns, not converted: {', '.join(unmapped)}", "warning")

    df = pd.DataFrame({"_squid_row": range(2, len(raw_df) + 2)}, index=raw_df.index)
    for src, dst in mapping.items():
        df[dst] = raw_df[src].astype(object)
    for f in schema.field_names:
        if f not in df.columns and f in derivable:
            df[f] = None
    for src in unmapped:
        df[f"src_{src}"] = raw_df[src].astype(object)
    raw_rows = len(df)
    cp1.add("Row count recorded", True, f"{raw_rows} source rows", "info")
    raw_canon = df.copy()
    prof = profile(raw_canon)

    # --- standardise -------------------------------------------------------
    std, changes = standardize_frame(df, schema)
    logs: List[dict] = []
    blocked = next((c for c, f in mapping.items() if f == "status" and norm_header(c) in BLOCKED_HEADERS), None)
    if blocked is not None:
        std["status"] = raw_canon["status"].map(read_blocked).astype(object)
        changes = changes[changes["field"] != "status"]
        logs.extend({"_squid_row": r, "field": "status", "before": b, "after": a,
                     "step": f"standardize: '{blocked}' column read as the opposite of active"}
                    for r, b, a in zip(std["_squid_row"], raw_canon["status"], std["status"]))
    if "account_type" in mapped_fields:
        std["account_subtype"] = raw_canon["account_type"].map(account_detail).astype(object)
    std, wlog = weights_to_kg(std)
    logs.extend(wlog)
    source_std = std

    # --- exact duplicates ----------------------------------------------------
    canon_cols = [c for c in schema.field_names if c in std.columns]
    exact = std.duplicated(subset=canon_cols, keep="first") if canon_cols else pd.Series(False, index=std.index)
    for r in std.loc[exact, "_squid_row"]:
        logs.append({"_squid_row": r, "field": "*", "before": None, "after": None,
                     "step": "dedupe: exact duplicate row removed"})
    exact_removed = int(exact.sum())
    duplicate_totals = _numeric_totals(std.loc[exact], schema)
    std = std.loc[~exact]

    # --- flag duplicates before merging (for the source check / before-score) ---
    dups_before = find_duplicates(std, schema, opt.fuzzy_threshold)
    key_dups_before = dups_before[dups_before["match"] == "key"] if len(dups_before) else dups_before
    pre_issues = validate(std, schema)
    blank_mand = int(((pre_issues["rule"] == "mandatory")).sum()) if len(pre_issues) else 0
    cp1.add("Duplicates flagged", True,
            f"{exact_removed} exact duplicate rows, {len(key_dups_before)} same-key pairs, "
            f"{len(dups_before) - len(key_dups_before)} similar-record pairs", "info")
    cp1.add("Blank mandatory fields flagged", True, f"{blank_mand} blank mandatory values", "info")
    dup_rows_before = len(set(dups_before["row_b"])) + exact_removed if len(dups_before) else exact_removed
    score_before = dataset_score(std, schema, pre_issues, duplicate_rows=dup_rows_before,
                                 changed_cells=len(changes))

    # --- merge same-key records -----------------------------------------------
    merged_rows = 0
    if opt.merge_key_duplicates and not missing:
        before_n = len(std)
        before_totals = _numeric_totals(std, schema)
        std, mlog = merge_key_duplicates(std, schema, opt.fuzzy_threshold)
        logs.extend(mlog)
        merged_rows = before_n - len(std)
        for f, v in _numeric_totals(std, schema).items():
            duplicate_totals[f] = round(duplicate_totals.get(f, 0.0) + before_totals[f] - v, 6)

    # --- classify -------------------------------------------------------------
    if not missing:
        type_field = {"item": "item_type", "product": "product_type"}.get(entity)
        std, clog = classify(std, schema, opt.home_country, opt.category_rules, opt.coa_digit_rules)
        logs.extend(clog)
        guessed = [c["after"] for c in clog if c["field"] == type_field]
        if guessed:
            cp1.add("Item types filled in", False,
                    f"{len(guessed)} blank type(s) set from the unit or name ({guessed.count('Inventory')} Inventory, "
                    f"{guessed.count('Service')} Service); check them, most ERPs lock the type after posting", "warning")

    # --- validate & split -----------------------------------------------------
    issues = validate(std, schema)
    dups = find_duplicates(std, schema, opt.fuzzy_threshold)
    for _, d in dups.iterrows():
        issues = pd.concat([issues, pd.DataFrame([{
            "_squid_row": d["row_b"], "key": d["key_b"], "field": schema.name_field, "severity": "warning",
            "rule": "possible_duplicate", "message": f"possible duplicate of row {d['row_a']} ({d['detail']})",
            "value": d["key_a"]}])], ignore_index=True)
    err_rows = set(issues.loc[issues["severity"] == "error", "_squid_row"]) if len(issues) else set()
    if missing:
        err_rows = set(std["_squid_row"])
    scores = record_scores(std, schema, issues)
    std["_squid_quality_score"] = std["_squid_row"].map(scores)
    reasons = (issues[issues["severity"] == "error"].groupby("_squid_row")["message"]
               .apply(lambda m: "; ".join(dict.fromkeys(m))) if len(issues) else pd.Series(dtype=object))
    is_err = std["_squid_row"].isin(err_rows)
    rejected = std.loc[is_err].copy()
    rejected["_squid_reasons"] = rejected["_squid_row"].map(reasons).astype(object).fillna(
        "required columns missing" if missing else "")
    clean = std.loc[~is_err].copy().reset_index(drop=True)
    rejected = rejected.reset_index(drop=True)

    changes = pd.concat([changes, pd.DataFrame(logs, columns=CHANGE_COLUMNS)], ignore_index=True)
    clean_issues = issues[issues["_squid_row"].isin(set(clean["_squid_row"]))] if len(issues) else issues
    clean_dup_rows = len(set(dups["row_b"]) & set(clean["_squid_row"])) if len(dups) else 0
    score_after = dataset_score(clean, schema, clean_issues, duplicate_rows=clean_dup_rows, changed_cells=0)
    comp_after = completeness(clean, schema)

    # --- Checkpoint 1: the clean dataset itself --------------------------------
    rec = raw_rows == len(clean) + len(rejected) + merged_rows + exact_removed
    cp1.add("Rows reconcile", rec,
            f"{raw_rows} source = {len(clean)} clean + {len(rejected)} held back + {merged_rows} merged "
            f"+ {exact_removed} exact duplicates")
    totals = {"source": _numeric_totals(source_std, schema), "clean": _numeric_totals(clean, schema),
              "rejected": _numeric_totals(rejected, schema), "duplicates": duplicate_totals}
    if missing:
        cp1.add("Clean dataset built", False, "cannot clean without the required columns; map them and re-run")
    else:
        blank_clean = sum(int(clean[f].map(is_blank).sum()) for f in schema.mandatory if f in clean.columns)
        cp1.add("No blank mandatory fields in clean data", blank_clean == 0,
                f"{blank_clean} blank mandatory values remain")
        uniq = not clean[schema.key].duplicated().any()
        cp1.add("Keys unique in clean data", uniq, "every key appears once" if uniq else "duplicate keys remain")
        _check_totals(cp1, schema, source_std, clean, totals)
    if "weight" in clean.columns:
        units = clean["weight_uom"] if "weight_uom" in clean.columns else [None] * len(clean)
        unknown = sum(1 for w, u in zip(clean["weight"], units) if not is_blank(w) and is_blank(u))
        if unknown:
            cp1.add("Weight units known", False, f"{unknown} weight(s) have no unit and are taken as kilograms", "warning")
    if entity == "coa" and "parent_account" in clean.columns and len(rejected):
        held = set(rejected["account_code"].dropna())
        orphans = [k for k, p in zip(clean["account_code"], clean["parent_account"]) if p in held]
        if orphans:
            cp1.add("Parent accounts available", False,
                    f"{len(orphans)} account(s) sit under a parent that was held back: {', '.join(orphans[:5])}", "warning")
    cp1.add("Clean dataset not empty", len(clean) > 0, f"{len(clean)} clean records")
    if len(rejected):
        cp1.add("Records held back", False, f"{len(rejected)} records need fixing at source (see Rejected)", "warning")
    if len(dups):
        cp1.add("Possible duplicates to review", False, f"{len(dups)} similar-record pairs kept for review", "warning")

    manifest = {
        "entity": entity, "source_table": source_name, "raw_rows": raw_rows, "clean_rows": len(clean),
        "rejected_rows": len(rejected), "merged_rows": merged_rows, "exact_duplicates_removed": exact_removed,
        "totals": totals["clean"], "source_totals": totals["source"], "rejected_totals": totals["rejected"],
        "duplicate_totals": totals["duplicates"], "score_before": score_before["overall"],
        "score_after": score_after["overall"], "checkpoint1_passed": cp1.passed,
        "checkpoint1_failures": [f"{c.name}: {c.detail}" for c in cp1.failures],
    }
    readiness = readiness_for(cp1, score_after, len(clean), len(rejected), len(dups), opt.min_ready_score)
    return CleanTable(entity, source_name, schema, mapping, unmapped, raw_canon, clean, rejected, issues,
                      dups, changes, prof, score_before, score_after, comp_after, cp1, manifest, readiness)


def readiness_for(cp: CheckpointResult, score: Dict[str, float], clean_rows: int, rejected_rows: int,
                  dup_pairs: int, min_score: float) -> Dict[str, object]:
    """Data Readiness: is the clean dataset ready to load, and why not if it is not."""
    reasons, notes = [], []
    if not cp.passed:
        reasons += [f"{c.name}: {c.detail}" for c in cp.failures]
    if score.get("overall", 0) < min_score:
        reasons.append(f"quality score {score.get('overall')} is below the {min_score} threshold")
    if clean_rows == 0:
        reasons.append("no clean records")
    if rejected_rows:
        notes.append(f"{rejected_rows} records held back; fix them at source and re-run to include them")
    if dup_pairs:
        notes.append(f"{dup_pairs} possible duplicate pairs should be reviewed before go-live")
    return {"ready": not reasons, "reasons": reasons, "notes": notes}


def clean(source: Union[PathLike, List[PathLike], SourceData, pd.DataFrame, Dict[str, pd.DataFrame]],
          options: Optional[CleanOptions] = None, **kwargs) -> CleanResult:
    """Run Stage 1 on a file path or a list of them, a loaded SourceData, or DataFrame(s).

    Keyword arguments are forwarded to :class:`CleanOptions`, e.g.
    ``clean("legacy.xlsx", home_country="PK")``.
    """
    from .io import from_frames
    opt = options or CleanOptions(**kwargs)
    if isinstance(source, pd.DataFrame):
        source = from_frames({"data": source})
    elif isinstance(source, dict):
        source = from_frames(source)
    elif not isinstance(source, SourceData):
        source = load(source)
    tables: Dict[str, CleanTable] = {}
    skipped: Dict[str, str] = {}
    for name, df in source.tables.items():
        entity = opt.entities.get(name) or detect_entity(df.columns, source.sheet(name))[0]
        res = clean_table(df, name, entity, opt)
        if isinstance(res, str):
            skipped[name] = res
            continue
        key = res.entity
        if key in tables:  # two sheets of the same entity: keep both, distinct names
            key = table_key(res.entity, name, tables)
        tables[key] = res
    for t in tables.values():      # say which table a check belongs to when several hold the same entity
        if sum(o.entity == t.entity for o in tables.values()) > 1:
            t.checkpoint1.entity = f"{t.schema.label} ({t.source_name})"
    return CleanResult(source, tables, skipped)
