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
from .schemas import EntitySchema, norm_header

BLANKS = {"", "NAN", "NONE", "NULL", "N/A", "#N/A", "-", "--", "?", "NIL", "UNKNOWN", "TBD"}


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


def is_placeholder(value: Any) -> bool:
    """Blank in source data. 'NA' counts here only: in clean data it is the code for Namibia."""
    return is_blank(value) or (isinstance(value, str) and value.strip().upper() == "NA")


def _ws(value: Any) -> Optional[str]:
    if is_placeholder(value):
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


NAMIBIA_OR_BLANK = "NA?"


def std_country(value: Any) -> Optional[str]:
    if isinstance(value, str) and value.strip().upper() == "NA":
        return NAMIBIA_OR_BLANK      # Namibia, or 'not available': a person has to say which
    text = _ws(value)
    if text is None:
        return None
    if text.upper() in ref.ISO_COUNTRIES:
        return text.upper()
    return ref.COUNTRY_LOOKUP.get(ref.country_key(text), text.upper())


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


_AMOUNT_SYMBOLS = re.compile("[$\u20ac\u00a3\u00a5\u20b9\u20a8]")
_GROUPED = {",": re.compile(r"\d{1,3}(?:,\d{2,3})*,\d{3}"), ".": re.compile(r"\d{1,3}(?:\.\d{3})+")}


def _strip_amount_words(text: str) -> str:
    """Remove currency words, symbols and the '/-' ending around an amount, and nothing else."""
    text = _AMOUNT_SYMBOLS.sub(" ", text).strip()
    before = None
    while before != text:
        before = text
        m = re.match(r"([A-Za-z]+)\.?\s*(?=\S)", text)
        if m and m.group(1).upper() in ref.AMOUNT_WORDS:
            text = text[m.end():]
        m = re.search(r"(?<![A-Za-z])([A-Za-z]+)\.?$", text)
        if m and m.group(1).upper() in ref.AMOUNT_WORDS:
            text = text[:m.start()].rstrip()
        text = re.sub(r"\s*/[-=]$", "", text)      # 'Rs. 500/-' is 500, not minus 500
    return text


def _parse_digits(text: str) -> Optional[float]:
    """Read digits with thousands and decimal separators; None if the grouping makes no sense."""
    if re.fullmatch(r"\d+(?:\.\d+)?[eE][+-]?\d+", text):   # spreadsheet notation, 1.5E+05
        return float(text)
    if re.fullmatch(r"\d{1,3}(?:[ '\u2019]\d{3})+(?:[.,]\d+)?", text):   # 1 234,50 or 1'234.50
        text = re.sub(r"[ '\u2019]", "", text)
        text = text.replace(",", ".")
    if not re.fullmatch(r"[\d.,]*\d[\d.,]*", text):
        return None
    if "," in text and "." in text:
        dec = "," if text.rfind(",") > text.rfind(".") else "."
        group = "." if dec == "," else ","
        head, _, tail = text.rpartition(dec)
        if dec in head or not re.fullmatch(r"\d*", tail) or not _GROUPED[group].fullmatch(head):
            return None
        return float(head.replace(group, "") + "." + (tail or "0"))
    for sep in ",.":
        if text.count(sep) > 1:         # 1,50,000 or 1.500.000: can only be thousands
            return float(text.replace(sep, "")) if _GROUPED[sep].fullmatch(text) else None
    if "," in text:                     # one comma: 1,500 is thousands; 1,5 and 0,125 are decimals
        head, _, tail = text.partition(",")
        if len(tail) == 3 and head.strip("0"):
            return float(head + tail) if re.fullmatch(r"[1-9]\d{0,2}", head) else None
        text = f"{head or 0}.{tail or 0}"
    return float(text)


def parse_number(value: Any) -> Any:
    """Parse legacy number formats: '1,234.50', '1.234,50', 'Rs. 500/-', '(120.00)', '12-', '1.5E+05'.

    Text that is not clearly one amount ('500 Cr', '2 lakh', '5 kg') is returned unchanged,
    so validation holds it back instead of loading a wrong figure.
    """
    if is_placeholder(value):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    original = str(value).strip()
    text = _strip_amount_words(original.replace("\u00a0", " ").replace("\u202f", " "))
    signs = 0
    if text.startswith("(") and text.endswith(")"):
        signs, text = 1, _strip_amount_words(text[1:-1])
    if text[:1] in ("-", "+"):
        signs, text = signs + (text[0] == "-"), _strip_amount_words(text[1:])
    if text.endswith("-"):
        signs, text = signs + 1, text[:-1].strip()
    number = _parse_digits(text) if signs <= 1 else None
    if number is None:
        return original
    return -number if signs and number else number


def parse_balance(value: Any) -> Any:
    """Parse a ledger balance. 'Dr' is positive and 'Cr' is negative: '500 Cr' -> -500."""
    text = "" if is_blank(value) else str(value).strip()
    m = (re.fullmatch(r"(?i)(?P<n>.*?\d.*?)\s*(?<![a-z])(?P<side>cr|dr|credit|debit)\.?", text)
         or re.fullmatch(r"(?i)(?P<side>cr|dr|credit|debit)(?![a-z])\.?\s*(?P<n>.*\d.*)", text))
    if not m:
        return parse_number(value)
    number = parse_number(m["n"])
    if not isinstance(number, float) or number < 0:   # '(500) Cr' has two signs: do not guess
        return text
    return -number if number and m["side"][0] in "cC" else number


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


def _account_key(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z ]", " ", text.upper())).strip()


def account_detail(value: Any) -> Optional[str]:
    """Finer account type behind a source value ('Receivable' -> 'asset_receivable'), if it names one exactly."""
    text = _ws(value)
    return ref.ACCOUNT_DETAIL_LOOKUP.get(_account_key(text)) if text else None


def std_posting_type(value: Any) -> Optional[str]:
    text = _ws(value)
    return ref.POSTING_TYPES.get(norm_header(text), text) if text else None


def std_account_type(value: Any) -> Optional[str]:
    text = _ws(value)
    if text is None:
        return None
    key = _account_key(text)
    for t in ref.ACCOUNT_TYPES:
        if key == t.upper():
            return t
    if key in ref.ACCOUNT_TYPE_SYNONYMS:
        return ref.ACCOUNT_TYPE_SYNONYMS[key]
    if key in ref.ACCOUNT_DETAIL_LOOKUP:
        return ref.ACCOUNT_DETAILS[ref.ACCOUNT_DETAIL_LOOKUP[key]][0]
    # The last word names the type ('Interest Income', 'Sales Tax Payable'), unless a word such as
    # 'prepaid' or 'accrued' moves it to the other statement. Anything else is left for a person.
    words = key.split(" ")
    if words[-1] in ref.ACCOUNT_TYPE_ENDINGS_ALWAYS:
        return ref.ACCOUNT_TYPE_ENDINGS_ALWAYS[words[-1]]
    if words[-1] in ref.ACCOUNT_TYPE_ENDINGS and not ref.ACCOUNT_TYPE_REVERSERS & set(words):
        return ref.ACCOUNT_TYPE_ENDINGS[words[-1]]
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
# fields where Dr/Cr is a sign; elsewhere 'Cr' may mean crore, so it is not interpreted
FIELD_STANDARDIZERS: Dict[str, Callable[[Any], Any]] = {
    "opening_balance": parse_balance,
    "posting_type": std_posting_type,
    "parent_account": std_id,       # must be written the same way as the account code it points to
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
        fn = FIELD_STANDARDIZERS.get(f.name, STANDARDIZERS[f.kind])
        before = out[f.name].tolist()
        after = [fn(v) for v in before]
        out[f.name] = pd.Series(after, index=out.index, dtype=object)
        for row, b, a in zip(out["_squid_row"], before, after):
            if not _same(b, a):
                changes.append({"_squid_row": row, "field": f.name,
                                "before": None if is_blank(b) else b, "after": a, "step": "standardize"})
    return out, pd.DataFrame(changes, columns=["_squid_row", "field", "before", "after", "step"])


def read_blocked(value: Any) -> Any:
    """Turn a 'Blocked' value into an active flag: blank and 'No' are active, 'Yes' is not."""
    if is_placeholder(value):
        return True
    if isinstance(value, bool):
        return not value
    key = _ws(value).upper()
    if key in ref.BLOCKED_YES:
        return False
    return True if key in ref.BLOCKED_NO else _ws(value)   # 'Ship' or 'Payment' blocks need a person


def weights_to_kg(df: pd.DataFrame) -> Tuple[pd.DataFrame, List[dict]]:
    """Convert weights given in another unit to kilograms."""
    log: List[dict] = []
    if not {"weight", "weight_uom"} <= set(df.columns):
        return df, log
    df = df.copy()
    for idx, w, u in zip(df.index, df["weight"], df["weight_uom"]):
        factor = ref.KG_PER_UNIT.get(u) if isinstance(u, str) else None
        if factor is None or u == "KG" or not isinstance(w, float):
            continue
        kg = round(w * factor, 9)
        df.at[idx, "weight"], df.at[idx, "weight_uom"] = kg, "KG"
        for f, before, after in (("weight", w, kg), ("weight_uom", u, "KG")):
            log.append({"_squid_row": df.at[idx, "_squid_row"], "field": f, "before": before, "after": after,
                        "step": "standardize: weight converted to kilograms"})
    return df, log
