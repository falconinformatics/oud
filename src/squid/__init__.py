"""SQUID - Standard Quality & Unified Information Data.

Pre-ERP master data cleansing and migration. Typical use::

    import squid

    cleaned = squid.clean("legacy_customers.xlsx", home_country="PK")   # Stage 1 + Checkpoint 1
    cleaned.save("out/clean.xlsx")

    conv = squid.convert(cleaned, target="d365fo")                       # Stage 2 + Checkpoint 2
    conv = squid.finalize(conv)                                          # Checkpoint 3
    conv.export("out/")                                                  # files, reports, archive
"""
__version__ = "0.1.0"

from .checkpoints import Check, CheckpointError, CheckpointResult  # noqa: E402
from .clean import CleanOptions, CleanResult, CleanTable, clean  # noqa: E402
from .convert import ConversionResult, convert, finalize, load_value_maps  # noqa: E402
from .erp import get_target, list_targets, register_target  # noqa: E402
from .io import SourceData, SourceError, load  # noqa: E402
from .schemas import SCHEMAS, detect_entity, get_schema  # noqa: E402


def run(source, target, out_dir, company_currency=None, value_maps=None, **clean_options):
    """Both stages in one call: clean, convert, finalize and export. Returns (clean, conversion, files)."""
    cleaned = clean(source, **clean_options)
    if not cleaned.passed:
        raise CheckpointError(next(t.checkpoint1 for t in cleaned.tables.values() if not t.passed))
    conv = finalize(convert(cleaned, target, company_currency=company_currency, value_maps=value_maps))
    files = conv.export(out_dir)
    return cleaned, conv, files


__all__ = [
    "__version__", "clean", "convert", "finalize", "run", "load_value_maps", "load", "CleanOptions", "CleanResult",
    "CleanTable", "ConversionResult", "CheckpointResult", "CheckpointError", "Check", "SourceData",
    "SourceError", "get_target", "list_targets", "register_target", "get_schema", "detect_entity", "SCHEMAS",
]
