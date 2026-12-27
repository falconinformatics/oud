"""Command line interface.

    squid assess  legacy.xlsx
    squid clean   legacy.xlsx -o out/clean.xlsx [--home-country PK]
    squid clean   customers.csv vendors.csv items.xlsx -o out/clean.xlsx
    squid convert out/clean.xlsx --target d365fo -o out/ [--value-map map.csv]
    squid run     legacy.xlsx --target odoo -o out/
    squid targets

Exit codes: 0 done, 1 error, 2 or 3 every table failed a checkpoint, 4 done but some tables were held back.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .checkpoints import CheckpointError, held_labels
from .clean import CleanOptions, clean
from .convert import convert, finalize, load_value_maps
from .erp import list_targets
from .io import SourceError


def _opts(a) -> CleanOptions:
    return CleanOptions(home_country=a.home_country, fuzzy_threshold=a.fuzzy, min_ready_score=a.min_score)


HELD_BACK = 4


def _report_held(held) -> int:
    """Name the tables that were left out, last, where they are seen. Returns the exit code."""
    if not held:
        return 0
    print(f"\nHELD BACK, not in the files: {', '.join(held_labels(held))}. Fix them and run again.")
    return HELD_BACK


def cmd_assess(a) -> int:
    res = clean(a.input, _opts(a))
    for e, t in res.tables.items():
        s = t.score_before
        print(f"\n{t.schema.label} ({t.source_name}): {t.manifest['raw_rows']} rows, quality {s['overall']} ({s['grade']})")
        print(f"  completeness {s['completeness']}  validity {s['validity']}  "
              f"uniqueness {s['uniqueness']}  consistency {s['consistency']}")
        print(f"  after cleaning: {t.score_after['overall']} ({t.score_after['grade']}), "
              f"{t.manifest['clean_rows']} clean / {t.manifest['rejected_rows']} held back")
        print("  ready to load:" , "YES" if t.readiness["ready"] else "NO - " + "; ".join(t.readiness["reasons"]))
    for name, why in res.skipped.items():
        print(f"\nSkipped {name!r}: {why}")
    return 0


def cmd_clean(a) -> int:
    if len(a.input) > 1 and not a.output:
        raise ValueError("several input files need an output file: add -o clean.xlsx")
    res = clean(a.input, _opts(a))
    print(res.summary())
    first = Path(a.input[0])
    out = Path(a.output or first.with_name(first.stem + "_clean.xlsx"))
    if not res.usable and not a.force:
        print("\nCheckpoint 1 failed: clean dataset not written (use --force to write it anyway).")
        return 2
    files = res.save(out, a.format, only_passed=not a.force)
    print("\nWrote:", *[str(f) for f in files], sep="\n  ")
    return 0 if a.force else _report_held(res.held_back)


def cmd_convert(a) -> int:
    maps = load_value_maps(a.value_map) if a.value_map else None
    return _finish(convert(a.input, a.target, value_maps=maps, company_currency=a.company_currency), a)


def _finish(conv, a) -> int:
    """Final check and export of the tables that passed."""
    if not conv.ready:
        print(conv.summary())
        print("\nCheckpoint 2 failed: nothing exported. Fix the clean dataset or supply --value-map.")
        return 2
    finalize(conv)
    print(conv.summary())
    if not conv.ready:
        print("\nCheckpoint 3 failed: nothing exported.")
        return 3
    files = conv.export(a.output, archive=a.archive)
    print("\nWrote:", *[str(f) for f in files["files"]], f"archive: {files['archive']}", sep="\n  ")
    return _report_held(conv.held_back)


def cmd_run(a) -> int:
    res = clean(a.input, _opts(a))
    print(res.summary())
    if not res.usable:
        print("\nCheckpoint 1 failed: stopping before conversion.")
        return 2
    res.save(Path(a.output) / "clean_dataset.xlsx", only_passed=True)
    maps = load_value_maps(a.value_map) if a.value_map else None
    return _finish(convert(res, a.target, value_maps=maps, company_currency=a.company_currency), a)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="squid", description="Pre-ERP master data cleansing and migration")
    p.add_argument("--version", action="version", version=f"squid {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("input", nargs="+", help="one or more Excel, CSV or SQLite files")
        sp.add_argument("--home-country", help="ISO-2 code used to classify DOMESTIC / FOREIGN parties")
        sp.add_argument("--fuzzy", type=float, default=0.88, help="name similarity for duplicate flags (0-1)")
        sp.add_argument("--min-score", type=float, default=80.0, help="readiness score threshold")

    sp = sub.add_parser("assess", help="profile and score source data")
    common(sp)
    sp.set_defaults(fn=cmd_assess)

    sp = sub.add_parser("clean", help="Stage 1: clean and validate (Checkpoint 1)")
    common(sp)
    sp.add_argument("-o", "--output", help="output file (.xlsx, .db) or folder for csv")
    sp.add_argument("-f", "--format", choices=["xlsx", "csv", "db"], help="output format")
    sp.add_argument("--force", action="store_true", help="write output even if Checkpoint 1 fails")
    sp.set_defaults(fn=cmd_clean)

    def currency(sp):
        sp.add_argument("--company-currency", help="currency of the company receiving the data, e.g. PKR")

    targets = [c for c, _ in list_targets()]
    sp = sub.add_parser("convert", help="Stage 2: convert a clean dataset for an ERP (Checkpoints 2 and 3)")
    sp.add_argument("input", nargs="+", help="clean dataset produced by 'squid clean' (several files if saved as CSV)")
    sp.add_argument("-t", "--target", required=True, help=f"one of {', '.join(targets)}")
    sp.add_argument("-o", "--output", required=True, help="output folder")
    sp.add_argument("--value-map", help="CSV/Excel cross-reference: entity,target_field,source_value,target_value")
    sp.add_argument("--archive", choices=["auto", "rar", "zip", "none"], default="auto")
    currency(sp)
    sp.set_defaults(fn=cmd_convert)

    sp = sub.add_parser("run", help="both stages end to end")
    common(sp)
    sp.add_argument("-t", "--target", required=True, help=f"one of {', '.join(targets)}")
    sp.add_argument("-o", "--output", required=True, help="output folder")
    sp.add_argument("--value-map", help="CSV/Excel cross-reference file")
    sp.add_argument("--archive", choices=["auto", "rar", "zip", "none"], default="auto")
    currency(sp)
    sp.set_defaults(fn=cmd_run)

    sp = sub.add_parser("targets", help="list supported ERPs")
    sp.set_defaults(fn=lambda a: print("\n".join(f"{c:8} {l}" for c, l in list_targets())) or 0)

    sp = sub.add_parser("app", help="open the desktop app")
    sp.set_defaults(fn=lambda a: __import__("squid.app", fromlist=["main"]).main() or 0)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except (SourceError, ValueError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    except CheckpointError as err:
        print(str(err), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
