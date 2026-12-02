"""Step 2: turn raw extracted facts into clean, canonical facts (no LLM, no grid access).

Input is whatever the LLM extractor returned (plain values, null where the policy does not say).
Nothing here guesses a missing fact; it only derives facts that follow from the others
(business type, vehicle age) and flags anything doubtful.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from datetime import date
from typing import Any

# ------------------------------------------------------------------ insurer names
_STOP = {"general", "insurance", "company", "co", "ltd", "limited", "pvt", "private", "the", "of", "india"}

INSURER_KEYS = {
    "go digit": "go_digit",
    "tata aig": "tata_aig",
    "reliance": "reliance",
    "hdfc ergo": "hdfc_ergo",
}


def norm_insurer(name: str | None) -> str | None:
    """'TATA AIG GENERAL INSURANCE CO.LTD.' and 'Tata AIG General Insurance Company Limited' -> 'tata aig'."""
    if not name:
        return None
    toks = re.findall(r"[a-z0-9]+", name.lower())
    toks = [t for t in toks if t not in _STOP]
    return " ".join(toks) or None


def insurer_key(name: str | None) -> str | None:
    return INSURER_KEYS.get(norm_insurer(name) or "")


# ------------------------------------------------------------------ small canonicalisers
POLICY_TYPES = {
    "comprehensive": "comprehensive", "package": "comprehensive", "package policy": "comprehensive",
    "standalone_tp": "standalone_tp", "satp": "standalone_tp", "stp": "standalone_tp",
    "liability only": "standalone_tp", "third party": "standalone_tp", "tp only": "standalone_tp",
    "standalone_od": "standalone_od", "saod": "standalone_od", "sa od": "standalone_od", "own damage": "standalone_od",
}


def canon_policy_type(v):
    if v is None:
        return None
    k = str(v).strip().lower().replace("-", " ").replace("stand alone", "standalone")
    if k in POLICY_TYPES:
        return POLICY_TYPES[k]
    for needle, out in (("liability only", "standalone_tp"), ("package", "comprehensive"),
                        ("comprehensive", "comprehensive"), ("own damage only", "standalone_od")):
        if needle in k:
            return out
    return None


def canon_fuel(v):
    if v is None:
        return None
    k = str(v).strip().lower()
    if not k or k in {"na", "n/a", "null", "none", "not stated"}:
        return None
    if re.search(r"bi.?fuel", k):
        return "Bifuel"
    if "hybrid" in k:
        return "Hybrid"
    if "diesel" in k:
        return "Diesel"
    if "cng" in k:
        return "CNG"
    if "lpg" in k:
        return "LPG"
    if "petrol" in k:
        return "Petrol"
    if re.search(r"electric|\bev\b|battery", k):
        return "Electric"
    return None


def canon_rto(registration_number=None, rto_code=None):
    """'UP78FZ1372' / 'HR-26-FB-8239' / 'DL 9C AB 2893' / 'UP-78' -> 'UP78', 'HR26', 'DL09', 'UP78'."""
    for raw in (rto_code, registration_number):
        if not raw:
            continue
        m = re.match(r"^\s*([A-Za-z]{2})[\s-]*0*(\d{1,2})", str(raw))
        if m:
            return f"{m.group(1).upper()}{int(m.group(2)):02d}"
    return None


def _year(v):
    try:
        y = int(str(v)[:4])
        return y if 1980 <= y <= 2100 else None
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ facts
@dataclass
class Facts:
    insurer: str | None = None
    insurer_key: str | None = None
    previous_insurer: str | None = None
    business_type: str = "unknown"          # new | renewal | rollover | unknown
    vehicle_class: str | None = None
    policy_type: str | None = None
    make: str | None = None
    model: str | None = None
    fuel: str | None = None
    rto: str | None = None
    rto_location: str | None = None         # label printed on the policy, e.g. "DELHI"
    cc: int | None = None
    mfg_year: int | None = None
    reg_year: int | None = None
    policy_start: str | None = None
    age_min: float | None = None            # age in years, as a range because only a year is known
    age_max: float | None = None
    age_basis: str | None = None
    ncb_percent: float | None = None        # NCB discount actually applied on this policy
    ncb_applied: bool | None = None
    addons: list[str] = field(default_factory=list)
    broker_gwp_slab: str | None = None
    grid_vehicle_type: str | None = None    # only if the insurer's model->type table is available
    premium: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)   # normalisation notes (shown in the trace)


def normalize(raw: dict) -> Facts:
    f = Facts()
    notes = f.notes
    f.insurer = raw.get("insurer")
    f.insurer_key = insurer_key(f.insurer)
    f.previous_insurer = raw.get("previous_insurer")
    f.vehicle_class = (raw.get("vehicle_class") or None)
    f.policy_type = canon_policy_type(raw.get("policy_type"))
    f.make, f.model = raw.get("make"), raw.get("model")
    f.fuel = canon_fuel(raw.get("fuel"))
    if raw.get("fuel") and not f.fuel:
        notes.append(f"Fuel value '{raw.get('fuel')}' not recognised; treated as missing.")
    f.rto = canon_rto(raw.get("registration_number"), raw.get("rto_code"))
    f.rto_location = (raw.get("rto_location") or None)
    cc = raw.get("cc")
    f.cc = int(cc) if isinstance(cc, (int, float)) and cc > 0 else None
    f.policy_start = raw.get("policy_start")
    f.premium = raw.get("premium") or {}
    f.addons = [str(a) for a in (raw.get("addons") or [])]
    f.broker_gwp_slab = raw.get("broker_gwp_slab")
    f.grid_vehicle_type = raw.get("grid_vehicle_type")

    # business type: same insurer = renewal (challenge rule); different = rollover
    cur, prev = norm_insurer(f.insurer), norm_insurer(f.previous_insurer)
    if raw.get("is_brand_new") is True:
        f.business_type = "new"
        notes.append("Brand-new vehicle -> business type 'new'.")
    elif cur and prev:
        f.business_type = "renewal" if cur == prev else "rollover"
        notes.append(f"Current insurer '{cur}' vs previous insurer '{prev}' -> {f.business_type}.")
    else:
        f.business_type = "unknown"
        notes.append("Previous insurer missing -> business type unknown.")

    # age: manufacture year if valid, else registration year
    start_year = _year(f.policy_start) or date.today().year
    mfg, reg = _year(raw.get("mfg_year")), _year(raw.get("reg_year"))
    f.mfg_year, f.reg_year = mfg, reg
    base, basis = (mfg, "manufacture year") if mfg and mfg <= start_year else \
                  (reg, "registration year") if reg and reg <= start_year else (None, None)
    if base:
        diff = start_year - base
        f.age_min, f.age_max, f.age_basis = max(diff - 1, 0), diff, basis
        notes.append(f"Age from {basis} {base}: between {f.age_min} and {f.age_max} years (year-level precision).")
        if basis == "registration year":
            notes.append("Manufacture year missing or invalid; registration year used instead.")
    else:
        notes.append("Vehicle age could not be derived.")

    # NCB
    ncb = raw.get("ncb_percent")
    if isinstance(ncb, (int, float)):
        f.ncb_percent = float(ncb)
        f.ncb_applied = ncb > 0
    if f.business_type == "new" and f.ncb_applied is None:
        f.ncb_applied = True
    return f


def facts_dict(f: Facts) -> dict:
    return asdict(f)
