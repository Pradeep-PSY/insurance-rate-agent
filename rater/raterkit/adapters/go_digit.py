"""Go Digit adapter: private car stand-alone TP, sheet '4W SATP' + RTO map '4W  RTO' (column 4WTP).

Lookup: RTO -> cluster (RTO sheet), then rows of that cluster keyed by Segment (fuel + CC band) and Age.
Rate column is 'Max CD2' (fraction in the sheet; reported here as percent).
"""
import openpyxl

from ..core import (Cand, Ctx, NeedsFact, NoCandidate, Unsupported, comp_from_candidates,
                    comp_not_applicable, file_info, norm, xl_cite)
from ..normalize import Facts

RATE_SHEET = "4W SATP"
RTO_SHEET = "4W  RTO"
FUEL_LIMITS = {"PETROL": 1000, "CNG": 1000, "DIESEL": 1500}


def _cols(ws, hdr_row, wanted):
    found = {}
    for c in ws[hdr_row]:
        h = norm(c.value)
        for k, w in wanted.items():
            if k not in found and h == norm(w):
                found[k] = c.column_letter
    return found


class GoDigitAdapter:
    key = "go_digit"

    def __init__(self, path: str):
        self.path = path
        self.wb = openpyxl.load_workbook(path, data_only=True)

    def resolve(self, f: Facts, ctx: Ctx) -> dict:
        grid = file_info(self.path)
        if f.vehicle_class != "private_car":
            raise Unsupported(f"Go Digit adapter covers private cars only (vehicle class: {f.vehicle_class}).")
        if f.policy_type != "standalone_tp":
            raise Unsupported("The Go Digit workbook only has a private-car rate sheet for stand-alone TP ('4W SATP'); "
                              f"no rate sheet for policy type '{f.policy_type}'.")
        if not f.rto:
            raise NeedsFact("RTO code is missing, so the RTO cluster cannot be found.", ["rto"])
        ctx.step(f"Policy is a private-car stand-alone TP, so the rate sheet is '{RATE_SHEET}' and the RTO map is "
                 f"'{RTO_SHEET}' (column 4WTP). OD is not applicable.")

        # ---- RTO -> cluster
        ws_r = self.wb[RTO_SHEET]
        rc = _cols(ws_r, 2, {"rto": "RTO Code", "cluster": "4WTP"})
        if len(rc) < 2:
            raise Unsupported(f"Columns 'RTO Code'/'4WTP' not found in '{RTO_SHEET}'.")
        hits = [r for r in range(3, ws_r.max_row + 1) if norm(ws_r[f"{rc['rto']}{r}"].value) == f.rto]
        if not hits:
            raise Unsupported(f"RTO {f.rto} is not listed in '{RTO_SHEET}'.")
        clusters: dict[str, tuple[int, str]] = {}
        for r in hits:
            raw = ws_r[f"{rc['cluster']}{r}"].value
            clusters.setdefault(norm(raw), (r, raw))
        for cl, (r, raw) in clusters.items():
            ctx.step(f"RTO {f.rto} -> cluster '{raw}' ({RTO_SHEET}!{rc['rto']}{r}:{rc['cluster']}{r}).")

        # ---- rate sheet columns
        ws = self.wb[RATE_SHEET]
        c = _cols(ws, 2, {"cluster": "Cluster", "segment": "Segment", "age": "Age", "rate": "Max CD2", "note": "Note"})
        if len(c) < 5:
            raise Unsupported(f"Expected columns Cluster/Segment/Age/Max CD2/Note not found in '{RATE_SHEET}'.")

        # ---- enumerate unknowns
        fuel_opts = {"Petrol": ["PETROL"], "Hybrid": ["PETROL"], "CNG": ["CNG"], "Diesel": ["DIESEL"],
                     "Bifuel": ["PETROL", "CNG"], "LPG": ["LPG"], "Electric": ["ELECTRIC"]}.get(f.fuel) \
            if f.fuel else ["PETROL", "CNG", "DIESEL"]
        if f.fuel == "Hybrid":
            ctx.flag("minor", "Hybrid fuel was looked up as Petrol (the grid has no hybrid segment).")
        if f.fuel is None:
            ctx.step("Fuel is not stated on the policy, so every fuel segment in the cluster is checked.")

        cands: list[Cand] = []
        failures: list[str] = []
        decline_notes: list[tuple[int, str]] = []
        for cl, (rto_row, raw_cluster) in clusters.items():
            rows = [r for r in range(3, ws.max_row + 1) if norm(ws[f"{c['cluster']}{r}"].value) == cl]
            if not rows:
                failures.append(f"cluster '{raw_cluster}' has no rows in '{RATE_SHEET}' under that exact name")
                continue
            seg = {r: norm(ws[f"{c['segment']}{r}"].value) for r in rows}
            age = {r: norm(ws[f"{c['age']}{r}"].value) for r in rows}
            for r in rows:
                t = ws[f"{c['note']}{r}"].value
                if t and "declin" in str(t).lower():
                    decline_notes.append((r, str(t)))
            for fuel in fuel_opts:
                fuel_rows = [r for r in rows if seg[r].startswith(fuel)]
                if not fuel_rows:
                    failures.append(f"fuel {fuel} has no segment in cluster '{raw_cluster}'")
                    continue
                labels = {seg[r] for r in fuel_rows}
                lim = FUEL_LIMITS.get(fuel)
                if labels == {fuel}:
                    cc_opts = [None]
                else:
                    if lim is None:
                        failures.append(f"no CC rule for fuel {fuel}")
                        continue
                    if f.cc is None or f.cc == lim:
                        cc_opts = ["lt", "gt"]
                    else:
                        cc_opts = ["lt" if f.cc < lim else "gt"]
                for ccb in cc_opts:
                    segname = fuel if ccb is None else f"{fuel}{'<' if ccb == 'lt' else '>'}{lim}"
                    seg_rows = [r for r in fuel_rows if seg[r] == segname]
                    if not seg_rows:
                        failures.append(f"segment {segname} not in cluster '{raw_cluster}'")
                        continue
                    split = not (len(seg_rows) == 1 and age[seg_rows[0]] == "ALL")
                    age_opts = [None]
                    if split:
                        if f.age_min is None:
                            age_opts = ["<10", ">10"]
                        else:
                            age_opts = [b for b, ok in (("<10", f.age_min < 10), (">10", f.age_max >= 10)) if ok]
                    for ab in age_opts:
                        if split:
                            pick = [r for r in seg_rows if age[r] == ab]
                            if len(pick) != 1:
                                failures.append(f"age band {ab} not found for {segname} in '{raw_cluster}'")
                                continue
                            row = pick[0]
                        else:
                            row = seg_rows[0]
                        val = ws[f"{c['rate']}{row}"].value
                        if not isinstance(val, (int, float)):
                            failures.append(f"{RATE_SHEET}!{c['rate']}{row} is not a number")
                            continue
                        assume = {}
                        if len(clusters) > 1:
                            assume["cluster"] = raw_cluster
                        if len(fuel_opts) > 1:
                            assume["fuel"] = fuel.title() if fuel != "CNG" else "CNG"
                        if len(cc_opts) > 1:
                            assume["cc_band"] = f"<{lim}" if ccb == "lt" else f">{lim}"
                        if len(age_opts) > 1:
                            assume["age_band"] = ab
                        cites = [xl_cite(self.path, RTO_SHEET, f"{rc['rto']}{rto_row}:{rc['cluster']}{rto_row}"),
                                 xl_cite(self.path, RATE_SHEET, f"{c['cluster']}{row}:{c['rate']}{row}",
                                         rate_cell=f"{c['rate']}{row}", segment=segname, age=age[row])]
                        cands.append(Cand(assume, val * 100, cites))
                        ctx.step(f"Cluster '{raw_cluster}', segment '{segname}', age '{age[row]}' -> "
                                 f"{RATE_SHEET}!{c['rate']}{row} = {val} ({val * 100:g}%).")

        # ---- footnote check (decline notes anywhere in the cluster -> do not give a single number)
        force = None
        if decline_notes and cands:
            for r, t in decline_notes:
                ctx.cite(xl_cite(self.path, RATE_SHEET, f"{c['note']}{r}", text=t))
            force = ("The cluster carries a footnote about declined business: "
                     + "; ".join(f"{c['note']}{r}: '{t}'" for r, t in decline_notes)
                     + ". Check it against the policy before relying on the rate.")
            ctx.step("Footnote check: " + force)
        else:
            ctx.step(f"Footnote check: no decline note on the cluster rows ({c['note']} column).")

        tp = comp_from_candidates(cands, failures, force_ambiguous=force)
        if tp.get("status") == "resolved" and tp["percent"] == 0:
            ctx.warn("The grid shows 0 for this row; that may mean 'no commission' or 'declined'. Confirm with the insurer.")
        ctx.flag("minor", "The grid column is labelled 'Max CD2', read here as the maximum TP brokerage percent "
                          "(the workbook does not define CD2). The value is a ceiling.")
        ctx.flag("minor", "The rate sheet carries no insurer name; the workbook is read as Go Digit's grid "
                          "(its CV sheet header says 'Digit_FY 25-26').")
        return {"od": comp_not_applicable("Stand-alone TP policy: there is no OD component."),
                "tp": tp, "grid": grid}
