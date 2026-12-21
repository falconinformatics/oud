"""Data Standardization: bring codes, units, names and formats to one standard.

Every function is pure: it takes a raw value and returns the standardised value.
A value that cannot be standardised is returned unchanged (trimmed) so that
validation can flag it — Squid never guesses an ambiguous value.
"""
from __future__ import annotations

import math
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import pandas as pd

from . import reference as ref
from .schemas import EntitySchema

BLANKS = {"", "NAN", "NONE", "NULL", "N/A", "NA", "#N/A", "-", "--", "?", "NIL", "UNKNOWN", "TBD"}


def is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    if isinstance(value, str) and value.strip().upper() in BLANKS:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _ws(value: Any) -> Optional[str]:
    if is_blank(value):
        return None
    text = str(value).replace("\u00a0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    # Excel turns codes like 00123 into 123.0 when typed as numbers
    if re.fullmatch(r"-?\d+\.0", text):
        text = text[:-2]
    return text or None


def std_text(value: Any) -> Optional[str]:
    return _ws(value)


def std_id(value: Any) -> Optional[str]:
    text = _ws(value)
    if text is None:
        return None
    return re.sub(r"\s+", "", text).upper()


def std_code(value: Any) -> Optional[str]:
    text = _ws(value)
    return text.upper() if text is not None else None


def std_name(value: Any) -> Optional[str]:
    text = _ws(value)
    if text is None:
        return None
    letters = [c for c in text if c.isalpha()]
    if len(letters) > 3 and (text.isupper() or text.islower()):
        text = " ".join(w.capitalize() for w in text.split(" "))
    for pattern, repl in ref.LEGAL_SUFFIXES:
        text = re.sub(r"(?i)(?<![A-Za-z])" + pattern + r"\s*$", repl, text)
    text = re.sub(r"\s+,", ",", text).strip(" ,")
    return text


def std_email(value: Any) -> Optional[str]:
    text = _ws(value)
    if text is None:
        return None
    text = text.lower().replace(" ", "")
    text = re.sub(r"^mailto:", "", text)
    return text.rstrip(".;,")


def std_phone(value: Any) -> Optional[str]:
    text = _ws(value)
    if text is None:
        return None
    text = re.split(r"(?i)\s*(?:ext\.?|x)\s*\d+$", text)[0]
    plus = text.strip().startswith(("+", "00"))
    digits = re.sub(r"\D", "", text)
    if text.strip().startswith("00"):
        digits = digits[2:]
    if not digits:
        return text
    return ("+" if plus else "") + digits


def std_country(value: Any) -> Optional[str]:
    text = _ws(value)
    if text is None:
        return None
    key = text.upper().replace("_", " ")
    if key in ref.ISO_COUNTRIES:
        return key
    return ref.COUNTRY_SYNONYMS.get(key, ref.COUNTRY_SYNONYMS.get(key.replace(".", ""), text.upper()))


def std_currency(value: Any) -> Optional[str]:
    text = _ws(value)
    if text is None:
        return None
    key = text.upper()
    if key in ref.ISO_CURRENCIES:
        return key
    return ref.CURRENCY_SYNONYMS.get(key, ref.CURRENCY_SYNONYMS.get(key.rstrip("."), key))


def std_uom(value: Any) -> Optional[str]:
    text = _ws(value)
    if text is None:
        return None
    key = text.upper().rstrip(".")
    if key in ref.UOM_CANONICAL:
        return key
    return ref.UOM_SYNONYMS.get(key, key)


def parse_number(value: Any) -> Any:
    """Parse legacy number formats: '1,234.50', '1.234,50', '$ 99', '(120.00)', '12-'."""
    if is_blank(value):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value).strip()
    neg = False
    if text.startswith("(") and text.endswith(")"):
        neg, text = True, text[1:-1]
    if text.endswith("-"):
        neg, text = True, text[:-1]
    text = re.sub(r"[^\d,.\-]", "", text)
    if text.startswith("-"):
        neg, text = (not neg), text[1:]
    if not text or not re.search(r"\d", text):
        return str(value).strip()
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        head, _, tail = text.rpartition(",")
        text = text.replace(",", "") if len(tail) == 3 else head.replace(",", "") + "." + tail
    try:
        number = float(text)
    except ValueError:
        return str(value).strip()
    return -number if neg else number


def std_bool(value: Any) -> Any:
    text = _ws(value)
    if text is None:
        return None
    key = text.upper()
    if key in ref.TRUE_VALUES:
        return True
    if key in ref.FALSE_VALUES:
        return False
    return text


def std_account_type(value: Any) -> Optional[str]:
    text = _ws(value)
    if text is None:
        return None
    key = re.sub(r"[^A-Z ]", " ", text.upper())
    key = re.sub(r"\s+", " ", key).strip()
    for t in ref.ACCOUNT_TYPES:
        if key == t.upper():
            return t
    if key in ref.ACCOUNT_TYPE_SYNONYMS:
        return ref.ACCOUNT_TYPE_SYNONYMS[key]
    for word in key.split(" "):
        if word in ref.ACCOUNT_TYPE_SYNONYMS and len(word) > 1:
            return ref.ACCOUNT_TYPE_SYNONYMS[word]
    return text


def std_item_type(value: Any) -> Optional[str]:
    text = _ws(value)
    if text is None:
        return None
    key = text.upper().strip()
    for t in ref.ITEM_TYPES:
        if key == t.upper():
            return t
    return ref.ITEM_TYPE_SYNONYMS.get(key, ref.ITEM_TYPE_SYNONYMS.get(key.replace("_", " "), text))


STANDARDIZERS: Dict[str, Callable[[Any], Any]] = {
    "id": std_id, "code": std_code, "name": std_name, "text": std_text, "email": std_email,
    "phone": std_phone, "country": std_country, "currency": std_currency, "uom": std_uom,
    "number": parse_number, "bool": std_bool, "account_type": std_account_type,
    "item_type": std_item_type,
}


def _same(a: Any, b: Any) -> bool:
    if is_blank(a) and is_blank(b):
        return True
    if isinstance(a, float) or isinstance(b, float):
        try:
            return float(a) == float(b)
        except (TypeError, ValueError):
            return False
    return str(a) == str(b)


def standardize_frame(df: pd.DataFrame, schema: EntitySchema) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Standardise every canonical column of ``df``.

    Returns the standardised frame and a change log with one row per changed
    cell: ``_squid_row, field, before, after, step``.
    """
    out = df.copy()
    changes: List[dict] = []
    for f in schema.fields:
        if f.name not in out.columns:
            continue
        fn = STANDARDIZERS[f.kind]
        before = out[f.name].tolist()
        after = [fn(v) for v in before]
        out[f.name] = pd.Series(after, index=out.index, dtype=object)
        for row, b, a in zip(out["_squid_row"], before, after):
            if not _same(b, a):
                changes.append({"_squid_row": row, "field": f.name,
                                "before": None if is_blank(b) else b, "after": a, "step": "standardize"})
    return out, pd.DataFrame(changes, columns=["_squid_row", "field", "before", "after", "step"])
