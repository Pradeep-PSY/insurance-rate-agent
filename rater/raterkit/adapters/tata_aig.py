"""Tata AIG adapter: sheet 'Pvtcar', stand-alone TP (SATP) rows only.

Rows are keyed by Business Type + Vehicle Type + Fuel + Section (+ NCB/Add-on, always 'All' for SATP);
columns are RTO clusters. The grid does not contain a model->type table or an RTO->cluster table, so
  * the cluster comes from the RTO Location label printed on the policy (matched to a column header), and
  * an unknown Vehicle Type is enumerated: if every type gives the same rate the result is resolved.
"""
import openpyxl

from ..core import (Cand, Ctx, NeedsFact, Unsupported, comp_from_candidates, comp_not_applicable,
                    file_info, norm, xl_cite)
from ..normalize import Facts

SHEET = "Pvtcar"
HDR = 5
FIRST, LAST = 6, 565           # rows 3 (#REF!) and 567 (totals) are junk and are never read
CLUSTER_FIRST_COL = 13         # column M
BUSINESS = {"new": "Brand New", "renewal": "Renewal", "rollover": "Rollover"}


class TataAigAdapter:
    key = "tata_aig"

    def __init__(self, path: str):
        self.path = path
        self.wb = openpyxl.load_workbook(path, data_only=True)

    def resolve(self, f: Facts, ctx: Ctx) -> dict:
        grid = file_info(self.path)
        ws = self.wb[SHEET]
        if f.vehicle_class != "private_car":
            raise Unsupported(f"Tata AIG adapter covers private cars only (vehicle class: {f.vehicle_class}).")
        if f.policy_type != "standalone_tp":
            raise Unsupported("Only the stand-alone TP (SATP) rows of the Tata AIG grid are wired up and checked against "
                              f"a sample policy; policy type '{f.policy_type}' is not supported yet.")
        ctx.step("Policy is a private-car stand-alone TP, so rows with Section Text = SATP in sheet 'Pvtcar' apply. "
                 "OD is not applicable.")

        # ---- cluster column from the RTO Location label on the policy
        label = f.rto_location
        if not label:
            raise NeedsFact("The Tata AIG grid has no RTO->cluster table; it needs the RTO Location label printed on the "
                            "policy (e.g. 'DELHI'), which is missing.", ["rto_location"])
        col = None
        for c in ws[HDR]:
            if c.column >= CLUSTER_FIRST_COL and norm(c.value) == norm(label):
                col = c.column_letter
                break
        if col is None:
            raise NeedsFact(f"RTO Location '{label}' does not match any cluster column in the grid; "
                            "an RTO->cluster mapping is needed.", ["rto_cluster_mapping"])
        ctx.step(f"RTO Location on the policy is '{label}', which matches the grid cluster column {col} "
                 f"('{ws[f'{col}{HDR}'].value}').")
        ctx.cite(xl_cite(self.path, SHEET, f"{col}{HDR}", role="cluster column header"))
        ctx.flag("minor", "The cluster was matched from the RTO Location label printed on the policy, "
                          "because the workbook has no RTO-to-cluster table.")

        # ---- enumerate unknowns
        bus_opts = [BUSINESS[f.business_type]] if f.business_type in BUSINESS else list(BUSINESS.values())
        fuel_map = {"Petrol": ["Other Than Diesel"], "Hybrid": ["Other Than Diesel"], "LPG": ["Other Than Diesel"],
                    "CNG": ["CNG"], "Diesel": ["Diesel"], "Electric": ["Electric"],
                    "Bifuel": ["CNG", "Other Than Diesel"]}
        fuel_opts = fuel_map[f.fuel] if f.fuel else ["Diesel", "CNG", "Electric", "Other Than Diesel"]
        if f.fuel in ("Hybrid", "LPG"):
            ctx.flag("minor", f"Fuel '{f.fuel}' is not a listed fuel; it was read as 'Other Than Diesel'.")
        type_opts = [f.grid_vehicle_type] if f.grid_vehicle_type else sorted(
            {ws[f"G{r}"].value for r in range(FIRST, LAST + 1) if ws[f"G{r}"].value})
        if f.business_type not in BUSINESS:
            ctx.step("Business type could not be derived, so Brand New, Renewal and Rollover are all checked.")
        else:
            ctx.step(f"Business type is '{BUSINESS[f.business_type]}' ({'; '.join(n for n in f.notes if 'insurer' in n.lower())}).")
        if f.fuel is None:
            ctx.step("Fuel is not stated on the policy, so every fuel group is checked.")
        if not f.grid_vehicle_type:
            ctx.step("The grid's Vehicle Type (Mini, Compact, Mid Size...) cannot be derived: the workbook has no "
                     "model-to-type table. Every type is checked.")

        cands: list[Cand] = []
        failures: list[str] = []
        for bus in bus_opts:
            for vt in type_opts:
                for fuel in fuel_opts:
                    rows = [r for r in range(FIRST, LAST + 1)
                            if ws[f"H{r}"].value == bus and ws[f"G{r}"].value == vt and ws[f"I{r}"].value == fuel
                            and ws[f"J{r}"].value == "SATP"]
                    if len(rows) != 1:
                        failures.append(f"{bus}/{vt}/{fuel}/SATP: {len(rows)} rows")
                        continue
                    r = rows[0]
                    val = ws[f"{col}{r}"].value
                    if not isinstance(val, (int, float)):
                        failures.append(f"{SHEET}!{col}{r} is not a number")
                        continue
                    assume = {}
                    if len(bus_opts) > 1:
                        assume["business_type"] = bus
                    if len(type_opts) > 1:
                        assume["vehicle_type"] = vt
                    if len(fuel_opts) > 1:
                        assume["fuel"] = fuel
                    cites = [xl_cite(self.path, SHEET, f"G{r}:L{r}", rate_cell=f"{col}{r}",
                                     key=ws[f"F{r}"].value)]
                    cands.append(Cand(assume, val * 100, cites))

        tp = comp_from_candidates(cands, failures)
        if tp.get("status") == "resolved":
            ctx.step(f"Result: {len(cands)} grid row(s) checked; all give {tp['percent']:g}% "
                     f"(for example {tp['cites'][0]['sheet']}!{tp['cites'][0]['rate_cell']}).")
            if tp.get("collapsed_unknowns"):
                ctx.flag("minor", "Facts the policy does not settle ("
                                  + ", ".join(tp["collapsed_unknowns"]) + ") were all checked and give the same rate.")
        ctx.cite(xl_cite(self.path, SHEET, "F2", text=str(ws["F2"].value)))
        ctx.cite(xl_cite(self.path, SHEET, "F3", text=str(ws["F3"].value)))
        ctx.warn("Base commission only. Tata AIG applies an additional GWP-based incremental rule on top of this grid "
                 f"({SHEET}!F3).")
        ctx.warn(f"Per {SHEET}!F2 the SATP percent applies on Net Premium.")
        if f.policy_start and f.policy_start < "2025-11-01":
            ctx.warn("The Tata AIG grid applies to policies from 1 Nov 2025 (Pvtcar!F1); this policy starts earlier.")
        if tp.get("status") == "resolved" and tp["percent"] == 0:
            ctx.warn("The grid shows 0 for this row; that may mean 'no commission' or 'declined'.")
        return {"od": comp_not_applicable("Stand-alone TP policy: there is no OD component."),
                "tp": tp, "grid": grid}
