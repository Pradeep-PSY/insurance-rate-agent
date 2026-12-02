"""HDFC Ergo adapter. The grid is a 2-page PDF, digitised once into data/hdfc_ergo_grid_feb25.json
(tools/digitize_hdfc.py checks every rate against the PDF text).

Lookup: RTO state -> Zone 1/2, product (Package|SAOD), fuel group (Petrol incl. EV/Hybrid | Non-Petrol),
NCB vs N-NCB (Non-Petrol only), and 'Category' = the BROKER's comprehensive+SAOD GWP slab.
The slab is a property of the broker's volume, not of one policy, so it is never derived from the policy premium.
"""
import json
import os

from ..core import Cand, Ctx, NeedsFact, Unsupported, comp_from_candidates, comp_not_published, file_info, norm
from ..normalize import Facts

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "..", "data", "hdfc_ergo_grid_feb25.json")

# RTO state prefix -> grid labels (more than one label = the grid splits that state)
PREFIX = {
    "AN": ["ANDAMANS"], "AP": ["ANDHRA PRADESH"], "TS": ["Telangana"], "TG": ["Telangana"],
    "AR": ["Arunachal Pradesh"], "AS": ["Rest of Assam", "KAMRUP", "Nagaon"], "BR": ["Bihar"], "CG": ["Chhattisgarh"],
    "CH": ["Chandigarh"], "DD": ["DAMAN"], "DN": ["DADRA & NAGAR HAVELI"], "DL": ["Delhi"], "GA": ["GOA"],
    "GJ": ["AHMEDABAD", "VADODARA", "Rest of Gujarat"], "HP": ["Himachal Pradesh"], "HR": ["Haryana"],
    "JH": ["Jharkhand"], "JK": ["J&K"], "KA": ["BANGALORE", "Rest of Karnataka"], "KL": ["Kerala"],
    "MH": ["Maharashtra"], "ML": ["Meghalaya"], "MN": ["Manipur"], "MP": ["Madhya Pradesh"], "MZ": ["Mizoram"],
    "NL": ["Nagaland"], "OD": ["Odisha"], "OR": ["Odisha"], "PB": ["Punjab"], "RJ": ["Rajasthan"], "SK": ["Sikkim"],
    "TN": ["Rest of Tamil Nadu"], "TR": ["Tripura"], "UK": ["Uttarakhand"], "UP": ["Uttar Pradesh"], "WB": ["West Bengal"],
}
ALIASES = {"BANGALORE": ["BENGALURU"]}
PETROL_GROUP = {"Petrol", "Hybrid", "Electric"}
NONPETROL_GROUP = {"Diesel", "CNG", "LPG"}


def choose_labels(labels: list[str], location: str | None) -> list[str]:
    if len(labels) == 1:
        return labels
    loc = norm(location)
    if loc:
        named = [l for l in labels if not l.lower().startswith("rest of")
                 and any(norm(x) in loc for x in [l] + ALIASES.get(l, []))]
        if named:
            return named[:1]
        rest = [l for l in labels if l.lower().startswith("rest of")]
        if rest:
            return rest
    return labels


class HdfcErgoAdapter:
    key = "hdfc_ergo"

    def __init__(self, path: str):
        self.path = path            # the PDF (for file info / citations)
        self.data = json.load(open(DATA))

    def resolve(self, f: Facts, ctx: Ctx) -> dict:
        d = self.data
        pdf = os.path.basename(self.path)
        grid = {**file_info(self.path), "digitised_json": os.path.basename(DATA),
                "effective_from": d["effective_from"]}
        if f.vehicle_class != "private_car":
            raise Unsupported(f"HDFC Ergo adapter covers private cars only (vehicle class: {f.vehicle_class}).")
        if f.policy_type == "standalone_tp":
            raise Unsupported("The HDFC Ergo grid lists Package and SAOD rates only; it has no stand-alone TP rate.")
        if f.policy_type not in ("comprehensive", "standalone_od"):
            raise NeedsFact("Policy type is missing or not recognised.", ["policy_type"])
        product = "package" if f.policy_type == "comprehensive" else "saod"
        ctx.step(f"Policy type '{f.policy_type}' -> '{product.upper() if product == 'saod' else 'Package'}' columns of the grid.")
        if not f.rto:
            raise NeedsFact("RTO code is missing, so the zone cannot be found.", ["rto"])

        # ---- zone
        prefix = f.rto[:2]
        if prefix not in PREFIX:
            raise Unsupported(f"RTO state '{prefix}' is not in the HDFC Ergo state/zone table.")
        labels = choose_labels(PREFIX[prefix], f.rto_location)
        sz = {x["grid_label"]: x for x in d["state_zone"]}
        zone_opts = []
        for lab in labels:
            e = sz[lab]
            zone_opts.append((lab, str(e["zone"]), e["page"]))
            ctx.step(f"RTO {f.rto} (state {prefix}) -> grid entry '{lab}' -> Zone {e['zone']} "
                     f"({pdf} page {e['page']}, state/zone table).")
        if len(labels) > 1:
            ctx.step("The grid splits this state by city and the policy does not settle which part applies; "
                     "each part is checked.")

        # ---- fuel group
        if f.fuel in PETROL_GROUP:
            fuel_opts = [("petrol", "Petrol (incl. EV / Hybrid)")]
            if f.fuel in ("Electric", "Hybrid"):
                ctx.step(f"Footnote (page 1): EV and Hybrid are considered in the Petrol grid, so '{f.fuel}' uses the Petrol columns.")
        elif f.fuel in NONPETROL_GROUP:
            fuel_opts = [("non_petrol", "Non-Petrol (Diesel / CNG / LPG)")]
        elif f.fuel == "Bifuel":
            fuel_opts = [("petrol", "Petrol (incl. EV / Hybrid)"), ("non_petrol", "Non-Petrol (Diesel / CNG / LPG)")]
            ctx.step("Fuel is 'Bifuel' (petrol + gas), which the grid does not classify; both groups are checked.")
        else:
            fuel_opts = [("petrol", "Petrol (incl. EV / Hybrid)"), ("non_petrol", "Non-Petrol (Diesel / CNG / LPG)")]
            ctx.step("Fuel is not stated on the policy, so both fuel groups are checked.")

        # ---- NCB
        if f.ncb_applied is None:
            ncb_opts = [True, False]
            ctx.step("NCB status is unknown; NCB and N-NCB are both checked (only the Non-Petrol columns differ).")
        else:
            ncb_opts = [f.ncb_applied]
            ctx.step(f"NCB applied on this policy: {f.ncb_percent if f.ncb_percent is not None else 'new business'}% -> "
                     f"{'NCB' if f.ncb_applied else 'N-NCB'}.")

        # ---- slab (broker volume)
        slabs = d["slabs"]
        if f.broker_gwp_slab:
            if f.broker_gwp_slab not in slabs:
                raise NeedsFact(f"broker_gwp_slab '{f.broker_gwp_slab}' is not one of {slabs}.", ["broker_gwp_slab"])
            slab_opts = [f.broker_gwp_slab]
            ctx.step(f"Broker GWP slab supplied: {f.broker_gwp_slab}.")
        else:
            slab_opts = list(slabs)
            ctx.step("The 'Category' slab is the broker's comprehensive + SAOD GWP (page 1 note). A single policy does "
                     "not show it, and the policy premium is NOT used as a substitute, so every slab is listed.")

        cands: list[Cand] = []
        for (lab, zone, page) in zone_opts:
            for (fg, fglabel) in fuel_opts:
                for ncb in ncb_opts:
                    col = "petrol" if fg == "petrol" else ("non_petrol_ncb" if ncb else "non_petrol_nncb")
                    colname = ("Petrol (NCB & N-NCB)" if fg == "petrol"
                               else "Non-Petrol > " + ("NCB" if ncb else "N-NCB"))
                    for i, slab in enumerate(slabs):
                        if slab not in slab_opts:
                            continue
                        val = d["tables"][zone][product][col][i]
                        a = {}
                        if len(zone_opts) > 1:
                            a["region"] = lab
                        if len(fuel_opts) > 1:
                            a["fuel"] = fglabel
                        if len(ncb_opts) > 1:
                            a["ncb"] = "NCB" if ncb else "N-NCB"
                        if len(slab_opts) > 1:
                            a["broker_gwp_slab"] = slab
                        cites = [{"file": pdf, "page": page, "table": "State to zone", "row": lab},
                                 {"file": pdf, "page": 1, "table": f"Zone {zone}", "row": slab,
                                  "column": f"{'Package' if product == 'package' else 'SAOD'} > {colname}",
                                  "grid_value": val}]
                        cands.append(Cand(a, val, cites))

        od = comp_from_candidates(cands, [])
        tp = comp_not_published("The HDFC Ergo grid publishes no separate TP rate; it also does not say which premium "
                                "the percent applies to.")
        if od.get("collapsed_unknowns"):
            ctx.flag("minor", "Facts the policy does not settle (" + ", ".join(od["collapsed_unknowns"])
                     + ") were all checked and give the same rate.")
        ctx.cite({"file": pdf, "page": 1, "table": "Footnotes", "row": d["slab_basis"]})
        ctx.warn(f"Grid is effective from {d['effective_from']}; no later HDFC Ergo grid was supplied. "
                 f"Policy starts {f.policy_start or 'on an unknown date'}.")
        return {"od": od, "tp": tp, "grid": grid}
