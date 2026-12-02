"""resolve(raw_facts) -> result dict.   Steps 2-6 of the pipeline. No LLM, no network.

    raw facts (from the LLM extractor)
      -> normalize()            clean facts, business type, age
      -> adapter for insurer    grid lookup, citations, candidates for any unknown fact
      -> status / confidence / trace
"""
from __future__ import annotations

import os
import yaml

from .adapters import ADAPTERS
from .core import Ctx, NeedsFact, Unsupported, confidence
from .normalize import facts_dict, normalize

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_RANK = {"resolved": 1, "ambiguous": 2, "unsupported": 3}
_adapter_cache: dict = {}


def _adapter(key: str, root: str):
    ck = (key, root)
    if ck not in _adapter_cache:
        cfg = yaml.safe_load(open(os.path.join(root, "config", "raters.yaml")))
        path = os.path.join(root, cfg[key])
        _adapter_cache[ck] = ADAPTERS[key](path)
    return _adapter_cache[ck]


def _line(comp: dict, name: str) -> str:
    a = comp.get("applicability")
    if a == "not_applicable":
        return f"{name}: not applicable ({comp['reason']})"
    if a == "not_published":
        return f"{name}: not published in the grid ({comp['reason']})"
    s = comp.get("status")
    if s == "resolved":
        return f"{name}: {comp['percent']:g}%"
    if s == "ambiguous":
        opts = "; ".join(f"if {', '.join(f'{k} = {v}' for k, v in r['if'].items()) or 'as read'}: {r['percent']:g}%"
                         for r in comp["conditional_rates"])
        return f"{name}: ambiguous. {opts}"
    return f"{name}: unsupported ({comp.get('reason')})"


def resolve(raw_facts: dict, root: str | None = None) -> dict:
    root = root or ROOT
    f = normalize(raw_facts)
    ctx = Ctx()
    for n in f.notes:
        ctx.step(n)
    result = {"status": None, "insurer": f.insurer, "insurer_key": f.insurer_key, "facts": facts_dict(f),
              "missing_facts": [], "reason": None}

    if not f.insurer_key:
        result.update(status="unsupported",
                      reason=f"No commission grid was supplied for insurer '{f.insurer}'.", rates={})
        ctx.step(result["reason"])
        return _finish(result, ctx)

    try:
        out = _adapter(f.insurer_key, root).resolve(f, ctx)
    except Unsupported as e:
        result.update(status="unsupported", reason=str(e), rates={})
        ctx.step(f"Unsupported: {e}")
        return _finish(result, ctx)
    except NeedsFact as e:
        result.update(status="ambiguous", reason=e.reason, missing_facts=e.missing, rates={})
        ctx.step(f"Cannot continue: {e.reason}")
        return _finish(result, ctx)

    rates = {k: out[k] for k in ("od", "tp")}
    status = "resolved"
    for comp in rates.values():
        if comp.get("applicability") == "applicable":
            s = comp["status"]
            if _RANK[s] > _RANK[status]:
                status = s
    reasons = [c["reason"] for c in rates.values() if c.get("status") in ("ambiguous", "unsupported")]
    result.update(status=status, rates=rates, grid=out["grid"], reason="; ".join(reasons) or None)
    for name, comp in rates.items():
        if comp.get("collapsed_unknowns"):
            ctx.step(f"{name.upper()}: every option for these unknown facts was checked and none changes the rate: "
                     + ", ".join(comp["collapsed_unknowns"]) + ".")
    ctx.step("Decision: " + " | ".join([_line(rates["od"], "OD"), _line(rates["tp"], "TP")]))
    # citations carried by the rate components
    for comp in rates.values():
        for c in comp.get("cites", []):
            ctx.cite(c)
        for r in comp.get("conditional_rates", []):
            for c in r["cites"]:
                ctx.cite(c)
    return _finish(result, ctx)


def _finish(result: dict, ctx: Ctx) -> dict:
    result["citations"] = ctx.cites
    result["warnings"] = ctx.warnings
    result["confidence"] = confidence(result["status"], ctx)
    result["trace"] = ctx.trace
    return result
