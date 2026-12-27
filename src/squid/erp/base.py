"""Generic ERP target model. Adding an ERP means describing its entities with these classes."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

import pandas as pd

TARGET_KINDS = ("key", "code", "text", "number", "enum", "uom", "const", "computed", "setup")


@dataclass
class TargetField:
    """One column of the ERP import file.

    kind:
      key      - the record identifier; too long is an error
      code     - a code value; too long is an error
      text     - descriptive text; too long is truncated with a warning
      number   - numeric value, carried as-is
      enum     - canonical value translated through ``values``; unknown is an error
      uom      - canonical unit translated through the target's ``uom_map``
      const    - fixed value from target configuration (``default``)
      computed - built by ``fn(frame) -> Series`` from several canonical fields
      setup    - a code that only exists in the receiving company (posting groups);
                 left blank and reported until the value map supplies it
    """
    name: str
    source: Optional[str] = None
    kind: str = "text"
    required: bool = False
    max_length: Optional[int] = None
    values: Optional[Dict[Any, Any]] = None
    default: Any = None
    transform: Optional[Callable[[Any], Any]] = None
    fn: Optional[Callable[[pd.DataFrame], pd.Series]] = None
    detail: Optional[str] = None   # finer field that is used instead of ``source`` where ``values`` knows it
    consumes: Tuple[str, ...] = ()
    reconcile: Optional[Tuple[str, float]] = None   # (canonical numeric field, sign) for CP3 totals
    unique: bool = False       # two records may not share a value, or the ERP overwrites one
    company_currency: str = ""  # "blank": leave out the company's own currency; "amount": amounts are read in it
    only_for: Tuple[Any, ...] = ()   # setup fields: source values that need the code (default: all)
    note: str = ""

    @property
    def sources(self) -> Tuple[str, ...]:
        return ((self.source,) if self.source else ()) + tuple(self.consumes)


@dataclass
class TargetEntity:
    entity: str            # canonical entity (customer, vendor, item, product, coa)
    target_name: str       # ERP entity / table name, used as sheet name
    key: str               # target field holding the record key
    fields: List[TargetField]
    file_stem: str = ""
    note: str = ""
    headings: str = ""     # what to do with heading accounts, for ERPs that have no such record
    totals: str = ""       # what to do with total accounts after loading, for ERPs that have them
    table: str = ""        # ERP table the records land in, when several entities share one; default target_name

    def field(self, name: str) -> TargetField:
        return next(f for f in self.fields if f.name == name)


@dataclass
class ERPTarget:
    code: str
    label: str
    entities: Dict[str, TargetEntity]
    uom_map: Dict[str, str]
    custom_uoms: Tuple[str, ...] = ()   # units the user must create in the ERP before loading
    note: str = ""

    def entity(self, name: str) -> TargetEntity:
        try:
            return self.entities[name]
        except KeyError:
            raise ValueError(f"{self.label} has no mapping for {name!r}") from None


TARGETS: Dict[str, ERPTarget] = {}


def register_target(target: ERPTarget) -> ERPTarget:
    """Register an ERP target so convert(), the CLI and the desktop app offer it."""
    TARGETS[target.code] = target
    return target


def get_target(code: str) -> ERPTarget:
    key = code.lower().replace(" ", "").replace("-", "").replace("_", "")
    aliases = {"d365": "d365fo", "d365fo": "d365fo", "dynamics365fo": "d365fo", "fo": "d365fo",
               "financeandoperations": "d365fo", "bc": "bc", "businesscentral": "bc",
               "d365bc": "bc", "infor": "infor", "inform3": "infor", "m3": "infor", "odoo": "odoo"}
    code = aliases.get(key, code)
    try:
        return TARGETS[code]
    except KeyError:
        raise ValueError(f"Unknown ERP target {code!r}; available: {', '.join(TARGETS)}") from None


def list_targets() -> List[Tuple[str, str]]:
    return [(t.code, t.label) for t in TARGETS.values()]
