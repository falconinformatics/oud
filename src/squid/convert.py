"""Stage 2 - Convert: load clean data -> choose ERP -> map (Checkpoint 2) -> finish (Checkpoint 3)."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Union

import pandas as pd

from .checkpoints import CheckpointError, CheckpointResult, held_labels
from .clean import CleanResult, _numeric_totals
from .erp import ERPTarget, TargetEntity, get_target
from .io import PathLike, SourceData, excel_engine, load, table_key
from .reference import ACCOUNT_DETAILS, ISO_CURRENCIES
from .schemas import SCHEMAS, EntitySchema, detect_entity, get_schema
from .standardize import STANDARDIZERS, is_blank, is_placeholder

TOLERANCE = 0.005


def _empty(v) -> bool:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return True
    return isinstance(v, str) and v.strip() == ""


@dataclass
class ConvertedTable:
    entity: str
    schema: EntitySchema
    target_entity: TargetEntity
    source: pd.DataFrame      # left window: the user's clean data
    output: pd.DataFrame      # right window: same data in the ERP's format
    checkpoint2: CheckpointResult
    manifest: Dict[str, object]
    notes: List[str] = field(default_factory=list)
    checkpoint3: Optional[CheckpointResult] = None


@dataclass
class ConversionResult:
    target: ERPTarget
    tables: Dict[str, ConvertedTable]
    migrated: bool = False
    migrated_at: Optional[str] = None
    fingerprint: Optional[str] = None
    clean_result: Optional[CleanResult] = None
    not_converted: Dict[str, CheckpointResult] = field(default_factory=dict)   # tables that failed Checkpoint 1

    @property
    def passed(self) -> bool:
        """Every table passed. When only some did, see ``ready`` and ``held_back``."""
        return bool(self.tables) and not self.not_converted and \
            all(t.checkpoint2.passed for t in self.tables.values())

    @property
    def ready(self) -> Dict[str, ConvertedTable]:
        """Tables that passed every checkpoint run so far. Only these are exported."""
        return {k: t for k, t in self.tables.items()
                if t.checkpoint2.passed and (t.checkpoint3 is None or t.checkpoint3.passed)}

    @property
    def held_back(self) -> Dict[str, CheckpointResult]:
        """The checkpoint that stopped each table that cannot be loaded."""
        out = dict(self.not_converted)
        for k, t in self.tables.items():
            if k not in self.ready:
                out[k] = t.checkpoint2 if not t.checkpoint2.passed else t.checkpoint3
        return out

    @property
    def partly_migrated(self) -> bool:
        """Some tables passed the final check, but others were held back."""
        return not self.migrated and any(t.checkpoint3 for t in self.ready.values())

    @property
    def final_passed(self) -> bool:
        return self.migrated and all(t.checkpoint3 and t.checkpoint3.passed for t in self.tables.values())

    @property
    def checkpoints(self) -> List[CheckpointResult]:
        out = list(self.not_converted.values())
        for t in self.tables.values():
            out.append(t.checkpoint2)
            if t.checkpoint3:
                out.append(t.checkpoint3)
        return out

    def __getitem__(self, entity: str) -> ConvertedTable:
        return self.tables[entity]

    def summary(self) -> str:
        lines = [f"Target: {self.target.label}"]
        for t in self.tables.values():
            lines.append(f"{t.schema.label} -> {t.target_entity.target_name}: {len(t.output)} records")
            lines.append(t.checkpoint2.summary())
            if t.checkpoint3:
                lines.append(t.checkpoint3.summary())
        if self.migrated:
            lines.append(f"MIGRATED at {self.migrated_at} (fingerprint {self.fingerprint[:16]})")
        elif self.partly_migrated:
            lines.append(f"PARTLY MIGRATED at {self.migrated_at} (fingerprint {self.fingerprint[:16]})")
        for cp in self.not_converted.values():
            lines.append(cp.summary())
        if self.held_back:
            lines.append(f"HELD BACK: {', '.join(held_labels(self.held_back))}")
        return "\n".join(lines)

    def finish(self) -> "ConversionResult":
        return finalize(self)

    def export(self, folder: PathLike, **kwargs):
        from .export import export_all
        return export_all(self, folder, **kwargs)


# --------------------------------------------------------------------------
# Loading clean data back (Stage 2, step 1)
# --------------------------------------------------------------------------

def _failed_in_stage1(manifest: dict) -> CheckpointResult:
    """Checkpoint 1 of a table that failed it before the clean file was saved."""
    entity, source = manifest.get("entity"), manifest.get("source_table")
    label = get_schema(entity).label if entity in SCHEMAS else str(entity or "Table")
    cp = CheckpointResult(1, "Source check", f"{label} ({source})" if source else label)
    for text in manifest.get("checkpoint1_failures") or ["Checkpoint 1: failed when the source was cleaned"]:
        name, _, detail = str(text).partition(": ")
        cp.add(name, False, detail)
    return cp


def _clean_tables(source) -> tuple:
    """Split a CleanResult, a clean file, or SourceData into the tables to convert and those that failed Stage 1.

    Returns ({name: (entity, frame, manifest)}, {name: (entity, Checkpoint 1)}).
    """
    if isinstance(source, CleanResult):
        return ({e: (t.entity, t.clean.copy(), t.manifest) for e, t in source.tables.items() if t.passed},
                {e: (t.entity, t.checkpoint1) for e, t in source.tables.items() if not t.passed})
    if not isinstance(source, SourceData):
        source = load(source)
    out, held = {}, {}
    for name, df in source.tables.items():
        sheet = source.sheet(name)
        entity = sheet if sheet in ("customer", "vendor", "item", "product", "coa") else detect_entity(df.columns, sheet)[0]
        if entity is None:
            continue
        manifest = source.manifest_for(name, entity)
        if manifest.get("checkpoint1_passed") is False:
            held[name] = (entity, _failed_in_stage1({"entity": entity, **manifest}))
            continue
        schema = get_schema(entity)
        df = df.copy()
        # values come back from files as text: re-apply typing (numbers, flags) without changing content
        for f in schema.fields:
            if f.name in df.columns and f.kind in ("number", "bool"):
                df[f.name] = df[f.name].map(STANDARDIZERS[f.kind]).astype(object)
            elif f.name in df.columns:
                src = df[f.name]
                empty = src.map(    # in clean data the country NA is Namibia
                    is_blank if f.kind == "country" else is_placeholder)
                df[f.name] = src.astype(object).mask(empty, None)
        if "_squid_row" not in df.columns:
            df["_squid_row"] = range(2, len(df) + 2)
        out[entity if entity not in out else table_key(entity, name, out)] = (entity, df, manifest)
    for name, manifest in source.left_out.items():
        held[name] = (manifest.get("entity"), _failed_in_stage1(manifest))
    if not out and not held:
        raise ValueError("No clean master data tables found in the file")
    return out, held


# --------------------------------------------------------------------------
# Mapping (Stage 2, step 3) + Checkpoint 2
# --------------------------------------------------------------------------

def _mapped(table: Dict, value) -> tuple:
    """Look a value up in the user's value map: (found, target value). '*' stands for any other value."""
    for k in (value, str(value)):
        if k in table:
            return True, table[k]
    folded = {str(k).casefold(): v for k, v in table.items()}
    if str(value).casefold() in folded:
        return True, folded[str(value).casefold()]
    return ("*" in table), table.get("*")


def _check_currency(cp: CheckpointResult, df: pd.DataFrame, target: ERPTarget, tentity: TargetEntity,
                    company: Optional[str]) -> None:
    """The ERP reads some fields in the company's own currency; say which records that affects."""
    uses = {tf.company_currency: tf for tf in tentity.fields if tf.company_currency}
    if not uses or "currency" not in df.columns:
        return
    if "blank" in uses and not company:
        cp.add("Company currency set", False,
               f"{uses['blank'].name} must be blank for records in the company's own currency; "
               "set the company currency so Squid can do this", "warning")
    if "amount" in uses and "credit_limit" in df.columns:
        rows = [c for c, v in zip(df["currency"], df["credit_limit"])
                if isinstance(v, (int, float)) and not is_blank(v) and v and not is_blank(c)]
        foreign = [c for c in rows if c != company] if company else (rows if len(set(rows)) > 1 else [])
        if foreign:
            cp.add("Credit limits in company currency", False,
                   f"{target.label} reads credit limits in the company currency{f' ({company})' if company else ''}, "
                   f"but {len(foreign)} belong to records in {', '.join(sorted(set(foreign)))}; amounts are not "
                   "converted, so check them", "warning")


def _check_accounts(cp: CheckpointResult, df: pd.DataFrame, tentity: TargetEntity) -> None:
    codes = set(df["account_code"])
    if "posting" in df.columns:
        heads = df[~df["posting"].map(is_blank) & (df["posting"] != "Posting")]
        if len(heads) and "opening_balance" in df.columns:
            bad = [k for k, b in zip(heads["account_code"], heads["opening_balance"]) if not is_blank(b) and b != 0]
            if bad:
                cp.add("Heading accounts have no balance", False,
                       f"balances cannot be posted to heading accounts: {', '.join(map(str, bad[:5]))}")
        if len(heads) and tentity.headings:
            cp.add("Heading accounts", False, f"{len(heads)} heading account(s) "
                   f"({', '.join(heads['account_code'].astype(str).head(5))}). {tentity.headings}", "warning")
        totals = df[df["posting"].isin(["Total", "End-Total"])]
        if len(totals) and tentity.totals:
            cp.add("Total accounts", False, f"{len(totals)} total account(s) "
                   f"({', '.join(totals['account_code'].astype(str).head(5))}). {tentity.totals}", "warning")
    if "parent_account" in df.columns and any(tf.source == "parent_account" for tf in tentity.fields):
        absent = sorted({str(p) for p in df["parent_account"] if not is_blank(p) and p not in codes})
        if absent:
            cp.add("Parent accounts in this file", False,
                   f"not in this file, so they must already exist in the ERP: {', '.join(absent[:5])}", "warning")


def map_table(df: pd.DataFrame, schema: EntitySchema, target: ERPTarget, tentity: TargetEntity,
              value_maps: Optional[Dict[str, Dict]] = None, truncate: bool = True,
              company_currency: Optional[str] = None):
    """Build the ERP-format frame and Checkpoint 2 for one entity."""
    value_maps = value_maps or {}
    cp = CheckpointResult(2, "Conversion check", f"{schema.label} -> {target.label} {tentity.target_name}")
    out = pd.DataFrame(index=df.index)
    n = len(df)
    notes: List[str] = []

    # input is clean (guards against hand-edited files loaded in Stage 2)
    blanks = {f: int(df[f].map(is_blank).sum()) for f in schema.mandatory if f in df.columns}
    missing_cols = [f for f in schema.mandatory if f not in df.columns]
    dup_keys = int(df[schema.key].duplicated().sum()) if schema.key in df.columns else n
    ok = not missing_cols and not any(blanks.values()) and dup_keys == 0
    cp.add("Input is a clean dataset", ok,
           "mandatory fields complete and keys unique" if ok else
           f"missing columns {missing_cols}, blank mandatory {dict((k, v) for k, v in blanks.items() if v)}, "
           f"{dup_keys} duplicate keys")

    problems = {"length": [], "truncated": [], "code": [], "required": [], "lost": [], "invented": []}
    used_units = set()
    for f in schema.numeric:    # a text amount would load as garbage and be skipped by the totals
        bad = [str(v) for v in df[f] if not is_blank(v) and not isinstance(v, (int, float))] if f in df.columns else []
        if bad:
            problems["code"].append(f"{f}: {len(bad)} value(s) are not readable numbers ({', '.join(bad[:3])})")
    if {"weight", "weight_uom"} <= set(df.columns):
        other = sorted({str(u) for w, u in zip(df["weight"], df["weight_uom"])
                        if not is_blank(w) and not is_blank(u) and u != "KG"})
        if other:
            problems["code"].append(f"weight: must be in KG, found {', '.join(other)}; clean the file in Stage 1 first")
    setup = []
    for tf in tentity.fields:
        table = value_maps.get(tf.name, {})
        if tf.kind == "const":
            col = pd.Series([table.get("*", tf.default)] * n, index=df.index, dtype=object)
        elif tf.kind == "setup":
            src = df[tf.source] if tf.source in df.columns else pd.Series([None] * n, index=df.index, dtype=object)
            needed = src.map(lambda v: not tf.only_for or v in tf.only_for).astype(bool)
            col = pd.Series([_mapped(table, v)[1] if need else None for v, need in zip(src, needed)],
                            index=df.index, dtype=object)
            blank = int((needed & col.map(is_blank)).sum())
            if blank:
                setup.append(f"{tf.name} ({blank})")
        elif tf.kind == "computed":
            col = tf.fn(df).reindex(df.index) if all(c in df.columns for c in tf.consumes) else pd.Series([None] * n, index=df.index)
        else:
            src = df[tf.source] if tf.source in df.columns else pd.Series([None] * n, index=df.index, dtype=object)
            if tf.detail and tf.detail in df.columns:
                # the finer type wins, unless it contradicts the basic one or the user mapped the basic one
                src = pd.Series([d if (d in tf.values or d in table) and str(v) not in table
                                 and ACCOUNT_DETAILS.get(d, (None,))[0] == v else v
                                 for v, d in zip(src, df[tf.detail])], index=df.index, dtype=object)
            col = src.copy().astype(object)
            mask = ~src.map(is_blank)
            by_user = pd.Series(False, index=df.index)
            if table and tf.kind not in ("number", "key"):
                # user cross-reference, e.g. {"ITCL": {"ELECTRONICS": "ELEC"}}: written exactly as given
                hits = {v: _mapped(table, v) for v in set(col[mask])}
                by_user = mask & col.map(lambda v: not is_blank(v) and hits[v][0]).astype(bool)
                col[by_user] = col[by_user].map(lambda v: hits[v][1])
                mask = mask & ~by_user
            if tf.company_currency == "blank" and company_currency:
                own = mask & (src == company_currency)
                col[own] = ""
                mask = mask & ~own
            if tf.transform is not None:
                col[mask] = col[mask].map(tf.transform)
            if tf.kind == "enum":
                bad = sorted({str(v) for v in col[mask] if v not in tf.values})
                if bad:
                    problems["code"].append(f"{tf.name}: no {target.label} value for {', '.join(bad[:5])}")
                col[mask] = col[mask].map(lambda v: tf.values.get(v, v))
            elif tf.kind == "uom":
                used_units |= set(col[mask])
                bad = sorted({str(v) for v in col[mask] if v not in target.uom_map})
                if bad:
                    problems["code"].append(f"{tf.name}: unit(s) {', '.join(bad)} have no {target.label} unit")
                col[mask] = col[mask].map(lambda v: target.uom_map.get(v, v))
            # nothing dropped: every source value must survive the transform
            meant = {v for v in (tf.values or {}).values() if is_blank(v)}   # e.g. Blocked = "" for active records
            lost = int((mask & col.map(lambda v: is_blank(v) and v not in meant)).sum())
            if lost:
                problems["lost"].append(f"{tf.name}: {lost} value(s) of {tf.source} could not be converted")
        # lengths
        if tf.max_length:
            too_long = col.map(lambda v: not is_blank(v) and len(str(v)) > tf.max_length)
            k = int(too_long.sum())
            if k:
                if tf.kind == "text" and truncate:
                    col[too_long] = col[too_long].map(lambda v: str(v)[: tf.max_length])
                    problems["truncated"].append(f"{tf.name}: {k} value(s) cut to {tf.max_length} characters")
                else:
                    sample = ", ".join(str(v) for v in col[too_long].head(3))
                    problems["length"].append(f"{tf.name}: {k} value(s) longer than {tf.max_length} ({sample})")
        if tf.required:
            nulls = int(col.map(_empty).sum())
            if nulls:
                problems["required"].append(f"{tf.name}: {nulls} blank")
        if tf.source and tf.kind not in ("const", "computed") and tf.source in df.columns:
            if int((~col.map(is_blank)).sum()) > int((~df[tf.source].map(is_blank)).sum()):
                problems["invented"].append(tf.name)
        out[tf.name] = col

    out = out.reset_index(drop=True)
    key_src = tentity.field(tentity.key).source
    in_keys = set(df[key_src]) if key_src in df.columns else set()
    out_keys = set(out[tentity.key])
    mapped_all = len(out) == n and in_keys == out_keys
    cp.add("Every record mapped", mapped_all,
           f"{n} clean records -> {len(out)} {tentity.target_name} records, keys identical" if mapped_all
           else f"{n} in, {len(out)} out; {len(in_keys - out_keys)} keys dropped, {len(out_keys - in_keys)} keys invented")

    consumed = set()
    for tf in tentity.fields:
        consumed |= set(tf.sources)
    carried_off = [f for f in schema.field_names if f in df.columns and f not in consumed
                   and (~df[f].map(is_blank)).any()]
    cp.add("Source fields carried to target", not carried_off,
           "every populated field has a target column" if not carried_off else
           f"no {target.label} column for: {', '.join(carried_off)} (kept in the clean dataset)", "warning")
    cp.add("Required target fields populated", not problems["required"],
           "all required columns filled" if not problems["required"] else "; ".join(problems["required"]))
    cp.add("Codes and units valid for target", not problems["code"],
           "all codes, types and units translate" if not problems["code"] else "; ".join(problems["code"]))
    cp.add("Field lengths within target limits", not problems["length"],
           "all codes fit" if not problems["length"] else "; ".join(problems["length"]))
    if problems["truncated"]:
        cp.add("Text truncated to fit", False, "; ".join(problems["truncated"]), "warning")
    cp.add("Nothing dropped", not problems["lost"], "every source value converted" if not problems["lost"]
           else "; ".join(problems["lost"]))
    cp.add("Nothing invented", not problems["invented"], "no target value without a source value"
           if not problems["invented"] else f"unexpected values in {', '.join(problems['invented'])}")
    for tf in tentity.fields:
        if tf.unique:
            clash = out[tf.name][out[tf.name].notna() & out[tf.name].duplicated(keep=False)]
            cp.add(f"Unique {tf.name} values", clash.empty, "no two records share one" if clash.empty else
                   f"shared by several records: {', '.join(sorted(set(map(str, clash)))[:5])}")
    _check_currency(cp, df, target, tentity, company_currency)
    if schema.name == "coa":
        _check_accounts(cp, df, tentity)
    if setup:
        cp.add("Setup codes supplied", False,
               f"blank until you add them to the value map (source_value * covers all records): {', '.join(setup)}; "
               "records without them load but cannot be posted", "warning")
    custom = sorted(set(target.uom_map.get(u, u) for u in used_units if u in target.custom_uoms))
    if custom:
        cp.add("Units to create in target", False,
               f"create these units in {target.label} before loading: {', '.join(custom)}", "warning")
    consts = [f"{tf.name}={tf.default}" for tf in tentity.fields if tf.kind == "const"]
    if consts:
        notes.append("Configuration defaults (check before loading): " + ", ".join(consts))
    notes += [f"{tf.name}: {tf.note}" for tf in tentity.fields if tf.note]
    return out, cp, notes


def table_label(t: "ConvertedTable", tables: Dict[str, "ConvertedTable"]) -> str:
    """'Customer', or 'Customer (source table)' when several tables hold customers."""
    source = (t.manifest or {}).get("source_table")
    several = sum(o.entity == t.entity for o in tables.values()) > 1
    return f"{t.schema.label} ({source})" if several and source else t.schema.label


def _check_shared_tables(tables: Dict[str, ConvertedTable]) -> None:
    """Records from different sheets must not use the same number in one ERP table: the last would win."""
    groups: Dict[str, List[str]] = {}
    for name, t in tables.items():
        groups.setdefault(t.target_entity.table or t.target_entity.target_name, []).append(name)
    for table, names in groups.items():
        if len(names) < 2:
            continue
        owners: Dict[str, List[str]] = {}
        for name in names:
            for k in set(tables[name].output[tables[name].target_entity.key].map(str)):
                owners.setdefault(k, []).append(name)
        clash = sorted(k for k, who in owners.items() if len(who) > 1)
        for name in names:
            mine = [k for k in clash if name in owners[k]]
            others = ", ".join(table_label(tables[n], tables) for n in names if n != name)
            tables[name].checkpoint2.add(
                "Numbers unique across sheets", not mine,
                f"no number is also used in {others}, which loads into the same {table} table" if not mine else
                f"{len(mine)} number(s) also used in {others}, which loads into the same {table} table: "
                f"{', '.join(mine[:5])}; keep each number in one table")


def convert(source: Union[CleanResult, PathLike, List[PathLike], SourceData], target: Union[str, ERPTarget],
            entities: Optional[List[str]] = None, value_maps: Optional[Dict[str, Dict[str, Dict]]] = None,
            truncate: bool = True, company_currency: Optional[str] = None) -> ConversionResult:
    """Convert a clean dataset into the chosen ERP's import format (Checkpoint 2).

    ``value_maps`` holds optional cross-reference tables per entity and target
    column, e.g. ``{"item": {"ITCL": {"ELECTRONICS": "ELEC"}}}``.
    ``company_currency`` is the currency of the company that receives the data, e.g. ``"PKR"``.

    A table that failed Checkpoint 1 is left out and listed in ``not_converted``; the others are converted.
    If every table failed, CheckpointError is raised.
    """
    company_currency = (company_currency or "").strip().upper() or None
    if company_currency and company_currency not in ISO_CURRENCIES:
        raise ValueError(f"Company currency {company_currency!r} is not a 3-letter currency code such as PKR")
    tgt = target if isinstance(target, ERPTarget) else get_target(target)
    tables, failed = _clean_tables(source)
    held = {k: cp for k, (entity, cp) in failed.items() if not entities or entity in entities}
    if held and not any(not entities or entity in entities for entity, _, _ in tables.values()):
        raise CheckpointError(next(iter(held.values())))
    out: Dict[str, ConvertedTable] = {}
    for key, (entity, df, manifest) in tables.items():
        if entities and entity not in entities:
            continue
        schema = get_schema(entity)
        tentity = tgt.entity(entity)
        mapped, cp2, notes = map_table(df, schema, tgt, tentity, (value_maps or {}).get(entity), truncate,
                                       company_currency)
        out[key] = ConvertedTable(entity, schema, tentity, df.reset_index(drop=True), mapped, cp2, manifest, notes)
    for t in out.values():
        t.checkpoint2.entity = f"{table_label(t, out)} -> {tgt.label} {t.target_entity.target_name}"
    _check_shared_tables(out)
    return ConversionResult(tgt, out, clean_result=source if isinstance(source, CleanResult) else None,
                            not_converted=held)


# --------------------------------------------------------------------------
# Finish (Stage 2, step 4) + Checkpoint 3
# --------------------------------------------------------------------------

def _fingerprint(conv: ConversionResult) -> str:
    h = hashlib.sha256()
    for key in sorted(conv.ready or conv.tables):
        h.update(key.encode())
        h.update(conv.tables[key].output.to_csv(index=False).encode("utf-8"))
    return h.hexdigest()


def finalize(conv: ConversionResult, force: bool = False) -> ConversionResult:
    """Run Checkpoint 3 and mark the master data as migrated if everything reconciles.

    Tables that failed Checkpoint 2 are held back while the others finish; the result is then
    ``partly_migrated``, not ``migrated``. If none passed, CheckpointError is raised.
    """
    failed_cp2 = [t.checkpoint2 for t in conv.tables.values() if not t.checkpoint2.passed]
    if failed_cp2 and len(failed_cp2) == len(conv.tables) and not force:
        raise CheckpointError(failed_cp2[0])
    for t in conv.tables.values():
        if not t.checkpoint2.passed and not force:
            continue
        cp = CheckpointResult(3, "Final check", f"{table_label(t, conv.tables)} -> {conv.target.label}")
        m = t.manifest or {}
        n_src, n_out = len(t.source), len(t.output)
        if m.get("raw_rows") is not None:
            accounted = int(m.get("clean_rows", 0)) + int(m.get("rejected_rows", 0)) + \
                int(m.get("merged_rows", 0)) + int(m.get("exact_duplicates_removed", 0))
            ok = accounted == int(m["raw_rows"]) and int(m.get("clean_rows", n_src)) == n_src == n_out
            cp.add("Row counts reconcile", ok,
                   f"source {m['raw_rows']} = clean {m.get('clean_rows')} + held back {m.get('rejected_rows')} + "
                   f"merged {m.get('merged_rows')} + duplicates {m.get('exact_duplicates_removed')}; "
                   f"clean {n_src} = output {n_out}")
        else:
            cp.add("Row counts reconcile", n_src == n_out, f"clean {n_src} = output {n_out} (no Stage 1 manifest found)")

        # totals: every numeric source field that reaches the target must sum to the same amount
        src_totals = _numeric_totals(t.source, t.schema)
        if m.get("totals"):
            for f, v in m["totals"].items():
                if f in src_totals and abs(src_totals[f] - float(v)) > TOLERANCE:
                    cp.add(f"Clean file total {f}", False,
                           f"clean file sums to {src_totals[f]:,.2f} but Stage 1 produced {float(v):,.2f}")
        rules: Dict[str, List[tuple]] = {}
        for tf in t.target_entity.fields:
            if tf.reconcile:
                rules.setdefault(tf.reconcile[0], []).append((tf.name, tf.reconcile[1], True))
            elif tf.kind == "number" and tf.source:
                rules.setdefault(tf.source, []).append((tf.name, 1.0, False))
        if not rules:
            cp.add("Totals match", True, "no numeric fields to reconcile", "info")
        for f, cols in rules.items():
            explicit = [c for c in cols if c[2]]
            cols = explicit or cols[:1]   # a field copied to several columns is counted once
            total = 0.0
            for name, sign, _ in cols:
                total += sign * sum(float(v) for v in t.output[name]
                                    if isinstance(v, (int, float)) and not isinstance(v, bool) and not pd.isna(v))
            expected = src_totals.get(f, 0.0)
            cp.add(f"Totals match: {f}", abs(total - expected) <= TOLERANCE,
                   f"clean {expected:,.2f} = output {total:,.2f}")
            if f in (m.get("source_totals") or {}):   # and back to the original file
                original = float(m["source_totals"][f])
                held = float((m.get("rejected_totals") or {}).get(f, 0.0))
                dup = float((m.get("duplicate_totals") or {}).get(f, 0.0))
                cp.add(f"Original file total: {f}", abs(original - total - held - dup) <= TOLERANCE,
                       f"original {original:,.2f} = output {total:,.2f} + held back {held:,.2f} + duplicates {dup:,.2f}")

        key_src = t.target_entity.field(t.target_entity.key).source
        same_keys = set(t.source[key_src]) == set(t.output[t.target_entity.key])
        cp.add("Keys reconcile", same_keys, "same record keys in source and output" if same_keys else "key sets differ")
        complete = t.checkpoint2.passed and (m.get("checkpoint1_passed", True) is not False)
        cp.add("Finite dataset complete", complete,
               "checkpoints 1 and 2 passed; dataset closed for migration" if complete
               else "an earlier checkpoint did not pass")
        t.checkpoint3 = cp
    conv.migrated = not conv.held_back
    conv.migrated_at = datetime.now().isoformat(timespec="seconds")
    conv.fingerprint = _fingerprint(conv)
    return conv


def load_value_maps(path: PathLike) -> Dict[str, Dict[str, Dict]]:
    """Read a cross-reference table (CSV or Excel) of old -> new code values.

    Columns: entity, target_field, source_value, target_value. Example row:
    ``customer, TEPY, NET30, 030`` turns NET30 into 030 in Infor's TEPY column.
    ``*`` as source value covers every value that has no row of its own.
    """
    from pathlib import Path as _P
    p = _P(path)
    df = pd.read_excel(p, dtype=str, engine=excel_engine(p)) if p.suffix.lower() in (".xlsx", ".xls") \
        else pd.read_csv(p, dtype=str)
    df.columns = [c.strip().lower() for c in df.columns]
    need = {"entity", "target_field", "source_value", "target_value"}
    if not need <= set(df.columns):
        raise ValueError(f"value map needs columns {sorted(need)}")
    maps: Dict[str, Dict[str, Dict]] = {}
    for _, r in df.fillna("").iterrows():
        maps.setdefault(r["entity"].strip().lower(), {}).setdefault(r["target_field"].strip(), {})[
            r["source_value"].strip()] = r["target_value"].strip()
    return maps
