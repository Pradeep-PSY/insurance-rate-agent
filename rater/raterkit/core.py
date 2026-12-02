"""Shared building blocks for all insurer adapters.

The key idea: an adapter never picks "one" answer when a fact is missing. It enumerates
every possible value of the unknown fact, looks each one up in the grid, and
`reduce_candidates` then keeps only the unknowns that actually change the rate:

  * every candidate gives the same percent  -> resolved (and we say which unknowns did not matter)
  * candidates differ                       -> ambiguous, with one conditional rate per relevant assumption
  * no candidate exists in the grid         -> unsupported
"""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field
from typing import Any


# ----------------------------------------------------------------------------- errors
class Unsupported(Exception):
    """Whole policy is outside what this grid covers."""


class NeedsFact(Exception):
    """A required fact is missing and cannot be enumerated (e.g. no RTO at all)."""

    def __init__(self, reason: str, missing: list[str] | None = None):
        super().__init__(reason)
        self.reason = reason
        self.missing = missing or []


class NoCandidate(Exception):
    """This particular combination of assumptions does not exist in the grid."""


# ----------------------------------------------------------------------------- candidates
@dataclass
class Cand:
    assumptions: dict[str, Any]          # e.g. {"fuel": "Petrol"}; only dimensions that were uncertain
    percent: float
    cites: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _pct(x: float) -> float:
    return round(float(x) + 1e-9, 4)


def reduce_candidates(cands: list[Cand]) -> dict:
    """Collapse candidates. Returns {"kind": resolved|ambiguous, ...}."""
    if not cands:
        return {"kind": "none"}
    dims: list[str] = []                      # first-seen order, so output follows the order adapters enumerate in
    for c in cands:
        for k in c.assumptions:
            if k not in dims:
                dims.append(k)
    relevant: list[str] = []
    for d in dims:
        others = [x for x in dims if x != d]
        groups: dict[tuple, set] = {}
        for c in cands:
            groups.setdefault(tuple(c.assumptions.get(o) for o in others), set()).add(_pct(c.percent))
        if any(len(v) > 1 for v in groups.values()):
            relevant.append(d)
    # dims that do not change the percent are dropped
    keep = relevant
    grouped: dict[tuple, list[Cand]] = {}
    for c in cands:
        grouped.setdefault(tuple((k, c.assumptions.get(k)) for k in keep), []).append(c)
    if any(len({_pct(c.percent) for c in g}) > 1 for g in grouped.values()):
        # candidate set is not a full product; fall back to keeping every dimension
        keep = dims
        grouped = {}
        for c in cands:
            grouped.setdefault(tuple((k, c.assumptions.get(k)) for k in keep), []).append(c)
    collapsed = [d for d in dims if d not in keep]
    rows = []
    for key, g in grouped.items():
        cites: list[dict] = []
        for c in g:
            for ct in c.cites:
                if ct not in cites:
                    cites.append(ct)
        notes: list[str] = []
        for c in g:
            for n in c.notes:
                if n not in notes:
                    notes.append(n)
        rows.append({"if": dict(key), "percent": _pct(g[0].percent), "cites": cites, "notes": notes})
    if len(rows) == 1:
        r = rows[0]
        return {"kind": "resolved", "percent": r["percent"], "cites": r["cites"], "notes": r["notes"],
                "collapsed": collapsed, "n_candidates": len(cands)}
    return {"kind": "ambiguous", "conditional_rates": rows, "collapsed": collapsed, "depends_on": keep}


# ----------------------------------------------------------------------------- components
def comp_not_applicable(reason: str) -> dict:
    return {"applicability": "not_applicable", "reason": reason}


def comp_not_published(reason: str) -> dict:
    return {"applicability": "not_published", "reason": reason}


def comp_from_candidates(cands: list[Cand], failures: list[str] | None = None,
                         force_ambiguous: str | None = None) -> dict:
    red = reduce_candidates(cands)
    if red["kind"] == "none":
        return {"applicability": "applicable", "status": "unsupported",
                "reason": "; ".join(failures or ["no matching row in the grid"])}
    if red["kind"] == "resolved":
        if force_ambiguous:
            return {"applicability": "applicable", "status": "ambiguous", "reason": force_ambiguous,
                    "conditional_rates": [{"if": {}, "percent": red["percent"], "cites": red["cites"], "notes": red["notes"]}]}
        return {"applicability": "applicable", "status": "resolved", "percent": red["percent"],
                "cites": red["cites"], "notes": red["notes"], "collapsed_unknowns": red["collapsed"]}
    out = {"applicability": "applicable", "status": "ambiguous",
           "reason": "The rate depends on facts the policy does not settle: " + ", ".join(red["depends_on"]) + ".",
           "depends_on": red["depends_on"],
           "conditional_rates": red["conditional_rates"], "collapsed_unknowns": red["collapsed"]}
    if force_ambiguous:
        out["reason"] = force_ambiguous
    return out


# ----------------------------------------------------------------------------- run context
class Ctx:
    """Collects the human-readable trace, citations and confidence flags for one resolve()."""

    def __init__(self):
        self.trace: list[str] = []
        self.cites: list[dict] = []
        self.flags: list[tuple[str, str]] = []      # (level, text) level = minor | major
        self.warnings: list[str] = []

    def step(self, text: str):
        self.trace.append(f"{len(self.trace) + 1}. {text}")

    def cite(self, c: dict):
        if c not in self.cites:
            self.cites.append(c)

    def flag(self, level: str, text: str):
        if (level, text) not in self.flags:
            self.flags.append((level, text))

    def warn(self, text: str):
        if text not in self.warnings:
            self.warnings.append(text)


def confidence(status: str, ctx: Ctx) -> dict:
    majors = [t for l, t in ctx.flags if l == "major"]
    minors = [t for l, t in ctx.flags if l == "minor"]
    if status == "unsupported":
        return {"level": "n/a", "reason": "No rate can be given from the supplied grids."}
    if status == "ambiguous":
        return {"level": "low", "reason": "The rate depends on facts the policy does not settle; "
                                          "conditional rates are listed instead of one number."}
    if majors:
        return {"level": "medium", "reason": " ".join(majors + minors)}
    if minors:
        return {"level": "medium_high", "reason": " ".join(minors)}
    return {"level": "high", "reason": "Every step maps through an explicit table or cell in the grid."}


# ----------------------------------------------------------------------------- helpers
def norm(s) -> str:
    return re.sub(r"\s+", " ", str(s)).strip().upper() if s is not None else ""


def file_info(path: str) -> dict:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return {"file": os.path.basename(path), "sha256": h.hexdigest()}


def xl_cite(path: str, sheet: str, rng: str, **extra) -> dict:
    d = {"file": os.path.basename(path), "sheet": sheet, "range": rng}
    d.update(extra)
    return d
