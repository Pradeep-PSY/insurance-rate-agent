"""Reliance adapter: sheet 'PRIVATE CAR COMP, SAOD & STP' (15 region rows x 4 rate columns) + 'RTO List'.

Columns: C Petrol/Bifuel/Comp, D Diesel/EV/Comp, E SA OD, F STP. Rates are whole percents (22.5 = 22.5%).
T&C used: H2 (payout on OD premium) and H3 (CC < 1000: PO is 5% lesser than the grid).
The T&C does not say whether '5% lesser' means 5 percentage points or 5% of the rate, so both are reported.
"""
import os
import re

import openpyxl
import yaml

from ..core import (Cand, Ctx, NeedsFact, Unsupported, comp_from_candidates, comp_not_applicable,
                    comp_not_published, file_info, norm, xl_cite)
from ..normalize import Facts

GRID = "PRIVATE CAR COMP, SAOD & STP"
RTO = "RTO List"
HERE = os.path.dirname(os.path.abspath(__file__))
REGION_MAP = os.path.join(HERE, "..", "..", "config", "reliance_region_map.yaml")
FIRST, LAST = 3, 17


class RelianceAdapter:
    key = "reliance"

    def __init__(self, path: str):
        self.path = path
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.wb = openpyxl.load_workbook(path, data_only=True)
        rows = yaml.safe_load(open(REGION_MAP))["rows"]
        self.city_to_row = {norm(city): (row, basis) for row, cities in rows.items() for city, basis in cities.items()}

    # ------------------------------------------------------------------
    def _row_index(self, ws):
        return {norm(ws[f"B{r}"].value): r for r in range(FIRST, LAST + 1) if ws[f"B{r}"].value}

    def resolve(self, f: Facts, ctx: Ctx) -> dict:
        grid = file_info(self.path)
        ws = self.wb[GRID]
        if f.vehicle_class != "private_car":
            raise Unsupported(f"Reliance adapter covers private cars only (vehicle class: {f.vehicle_class}).")
        if f.policy_type is None:
            raise NeedsFact("Policy type is missing.", ["policy_type"])
        if f.business_type == "new":
            raise Unsupported("The Reliance private-car sheet is titled 'Pvt Car Old Business Grid'; "
                              "brand-new business is not covered by it.")
        if not f.rto:
            raise NeedsFact("RTO code is missing, so the region cannot be found.", ["rto"])
        if f.business_type == "unknown":
            ctx.flag("minor", "Business type is unknown; the grid is for old business and it was assumed.")

        # ---- RTO -> Region_City
        wr = self.wb[RTO]
        hits = [r for r in range(2, wr.max_row + 1) if norm(wr[f"B{r}"].value) == f.rto]
        if not hits:
            raise Unsupported(f"RTO {f.rto} is not listed in '{RTO}'.")
        regions: dict[str, int] = {}
        for r in hits:
            regions.setdefault(wr[f"C{r}"].value, r)
        for city, r in regions.items():
            ctx.step(f"RTO {f.rto} -> Region_City '{city}', zone {wr[f'E{r}'].value} ({RTO}!B{r}:E{r}).")
        if len(regions) > 1:
            ctx.step(f"RTO {f.rto} is listed more than once with different regions ({', '.join(regions)}); each is checked.")

        # ---- Region_City -> grid row (our mapping table)
        idx = self._row_index(ws)
        region_rows: dict[str, tuple[int, str, str]] = {}
        for city, r in regions.items():
            m = self.city_to_row.get(norm(city))
            if not m:
                raise Unsupported(f"Region '{city}' (RTO {f.rto}) has no row in the Reliance private-car grid "
                                  "and no mapping to one; no rate is given.")
            label, basis = m
            gr = idx.get(norm(label))
            if gr is None:
                raise Unsupported(f"Mapping points to grid row '{label}', which is not in {GRID}!B{FIRST}:B{LAST}.")
            region_rows[city] = (gr, label, basis)
            ctx.step(f"Region '{city}' -> grid row {gr} '{ws[f'B{gr}'].value.strip()}' ({basis} match; "
                     "the workbook has no Region_City-to-row table, so this link is our own).")
            if basis == "inferred":
                ctx.flag("minor", f"Region '{city}' was linked to grid row '{ws[f'B{gr}'].value.strip()}' by judgement; "
                                  "the workbook does not state this link.")

        # ---- which column(s)
        pt = f.policy_type
        comps: dict[str, dict] = {}
        if pt == "comprehensive":
            col_opts = []     # (assumption label, column, note)
            by_fuel = {"Petrol": [("Petrol", "C", None)], "Hybrid": [("Hybrid", "C", "Hybrid read as Petrol/Bifuel (inferred)")],
                       "Bifuel": [("Bifuel", "C", None)],
                       "CNG": [("CNG", "C", "CNG read as the 'Bifuel' column; the grid has no CNG-only column")],
                       "LPG": [("LPG", "C", "LPG read as the 'Bifuel' column (inferred)")],
                       "Diesel": [("Diesel", "D", None)], "Electric": [("EV", "D", None)]}
            if f.fuel:
                col_opts = by_fuel[f.fuel]
                if f.fuel in ("CNG", "Hybrid", "LPG"):
                    ctx.flag("minor", by_fuel[f.fuel][0][2] + ".")
            else:
                col_opts = [("Petrol", "C", None), ("CNG", "C", "CNG read as the 'Bifuel' column; the grid has no CNG-only column"),
                            ("Diesel", "D", None), ("EV", "D", None)]
                ctx.step("Fuel is not stated on the policy. The comprehensive rate differs by fuel "
                         f"(column C Petrol/Bifuel vs column D Diesel/EV), so each fuel is listed.")
            od_cols = col_opts
            comps["tp"] = comp_not_published("The Reliance grid pays on OD premium (T&C H2); it publishes no TP rate "
                                             "for comprehensive policies.")
        elif pt == "standalone_od":
            od_cols = [(None, "E", None)]
            comps["tp"] = comp_not_applicable("Stand-alone OD policy: there is no TP component.")
        elif pt == "standalone_tp":
            od_cols = None
            comps["od"] = comp_not_applicable("Stand-alone TP policy: there is no OD component.")
        else:
            raise Unsupported(f"Policy type '{pt}' is not covered.")

        # ---- CC rule (T&C H3)
        cc_opts: list = [None]
        lt1000 = f.cc is not None and f.cc < 1000
        if f.cc is None:
            cc_opts = ["cc>=1000: no reduction", "minus 5 percentage points", "minus 5% of the rate"]
            ctx.step("CC is missing; the 'CC < 1000' reduction (H3) may or may not apply.")
        elif lt1000:
            cc_opts = ["minus 5 percentage points", "minus 5% of the rate"]
            ctx.step(f"CC is {f.cc} (< 1000), so T&C {GRID}!H3 applies: 'PO will be 5% lesser than the grid'. "
                     "It is not stated whether that is 5 percentage points or 5% of the rate, so both are shown.")
        else:
            ctx.step(f"CC is {f.cc} (not below 1000), so the CC reduction in H3 does not apply.")

        def apply_cc(rate, opt):
            if opt is None or opt.startswith("cc>=1000"):
                return rate
            return max(rate - 5, 0.0) if "points" in opt else rate * 0.95

        def build(col_opts_, which):
            cands, fails = [], []
            for city, (gr, label, basis) in region_rows.items():
                for (flabel, col, note) in col_opts_:
                    val = ws[f"{col}{gr}"].value
                    if not isinstance(val, (int, float)):
                        fails.append(f"{GRID}!{col}{gr} is not a number")
                        continue
                    for opt in cc_opts:
                        a = {}
                        if len(region_rows) > 1:
                            a["region"] = city
                        if len(col_opts_) > 1:
                            a["fuel"] = flabel
                        if len(cc_opts) > 1:
                            a["cc_rule"] = opt
                        cites = [xl_cite(self.path, RTO, f"B{regions[city]}:E{regions[city]}"),
                                 xl_cite(self.path, GRID, f"B{gr}", role="grid row", region=ws[f'B{gr}'].value.strip()),
                                 xl_cite(self.path, GRID, f"{col}{gr}", role="rate cell", column=ws[f"{col}2"].value, grid_value=val)]
                        if opt and not opt.startswith("cc>=1000"):
                            cites.append(xl_cite(self.path, GRID, "H3", text=str(ws["H3"].value)))
                        cands.append(Cand(a, apply_cc(val, opt), cites, [note] if note else []))
            return cands, fails

        if od_cols is not None:
            cands, fails = build(od_cols, "od")
            comps["od"] = comp_from_candidates(cands, fails)
            seen = set()
            for city, (gr, _, _) in region_rows.items():
                for (_, col, _) in od_cols:
                    if (col, gr) not in seen:
                        seen.add((col, gr))
                        ctx.step(f"Grid {GRID}!{col}{gr} ({ws[f'{col}2'].value}) = {ws[f'{col}{gr}'].value}.")
        else:
            cands, fails = build([(None, "F", None)], "tp")
            comps["tp"] = comp_from_candidates(cands, fails)
            for city, (gr, _, _) in region_rows.items():
                ctx.step(f"Grid {GRID}!F{gr} (STP) = {ws[f'F{gr}'].value}.")
            if comps["tp"].get("status") == "resolved" and comps["tp"]["percent"] == 0:
                ctx.warn("The grid shows 0 for stand-alone TP; that may mean 'no payout'. Confirm with the insurer.")

        # ---- T&C warnings (not applied automatically)
        ctx.cite(xl_cite(self.path, GRID, "H2", text=str(ws["H2"].value)))
        ctx.warn("Per the grid note (H2) the payout is made on OD premium.")
        adds = " | ".join(f.addons).lower()
        if re.search(r"tyre|return to invoice|\brti\b", adds):
            ctx.warn("T&C H6: an add-on bundle (Tyre / RTI) adds 2.5% payout. Not applied automatically.")
        if pt == "standalone_od" and re.search(r"zero dep|nil dep", adds):
            ctx.warn("T&C H4: stand-alone ZD policies are 2.5% lower than the grid. Not applied automatically.")
        ctx.flag("minor", "Reliance rates are whole percents in the sheet (22.5 means 22.5%).")
        return {**comps, "grid": grid}
