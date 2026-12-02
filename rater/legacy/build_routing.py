"""profile.json -> routing.yaml (draft). Rules deterministic hain; shak wali entries pe needs_review: true."""
import sys, json, yaml

# (sheet-name regex, vehicle_class, policy_type, rto_map_sheet, rto_map_column, role)
RULES = [
    (r"^4W SATP$",            "private_car", "standalone_tp", "4W  RTO", "4WTP", "rate_grid"),
    (r"^4W New Business",     "private_car", "new_business",  "4W  RTO", None,   "rate_grid"),
    (r"^4W\s+RTO$",           "private_car", "any",           None,      None,   "rto_map"),
    (r"^TW 1\+1 & SATP$",     "two_wheeler", "standalone_tp", "2W RTO's","2W_1+1 & SATP","rate_grid"),
    (r"^TW 1\+5$",            "two_wheeler", "long_term",     "2W RTO's","2W 1+5 & 5+5","rate_grid"),
    (r"^2W Grid 5\+5$",       "two_wheeler", "long_term",     "2W RTO's","2W 1+5 & 5+5","rate_grid"),
    (r"^TW SAOD",             "two_wheeler", "standalone_od", "2W RTO's","2W_SAOD","rate_grid"),
    (r"^2W RTO",              "two_wheeler", "any",           None,      None,   "rto_map"),
    (r"^CV Grid",             "commercial_vehicle", "any",    "CV RTO Mapping", None, "rate_grid"),
    (r"^HCV GRID",            "heavy_commercial", "any",      "CV RTO Mapping", None, "rate_grid"),
    (r"^TAXI",                "taxi",        "any",           "CV RTO Mapping", None, "rate_grid"),
    (r"^School & Staff Bus RTO", "bus",      "any",           None,      None,   "rto_map"),
    (r"^School & Staff Bus",  "bus",         "any",           "School & Staff Bus RTO", None, "rate_grid"),
    (r"^CV RTO Mapping",      "commercial_vehicle", "any",    None,      None,   "rto_map"),
]
import re

def build(profile):
    out = []
    for p in profile:
        title = p["sheet"]
        hit = next((r for r in RULES if re.search(r[0], title)), None)
        hdrs = list(p["headers"].values())
        rate_cols = [l for l, h in p["headers"].items() if h.lower().startswith(("max cd2", "cd2", "max cd1"))]
        e = {"sheet": title, "header_row": p["header_row"]}
        if hit is None:
            e.update(role="unknown", needs_review=True)
        else:
            _, vc, pt, rmap, rcol, role = hit
            e.update(role=role, vehicle_class=vc, policy_type=pt)
            if role == "rate_grid":
                e.update(rto_map_sheet=rmap, rto_map_column=rcol,
                         key_columns=[h for h in hdrs if h.lower() in ("cluster","segment","age","make","agency/pb clusters","agency/pb seg","pb_cluster","segement")],
                         rate_columns=rate_cols,
                         has_note_column="note" in " ".join(hdrs).lower(),
                         note_cells=p["n_notes"])
            # shak wali entries: RTO column ya policy type pakka nahi
            e["needs_review"] = bool(role == "rate_grid" and (rcol is None or len(rate_cols) > 1 or "brand" in title.lower()))
        out.append(e)
    return out

if __name__ == "__main__":
    prof = json.load(open(sys.argv[1]))
    yaml.safe_dump({"version": 1, "sheets": build(prof)}, open(sys.argv[2], "w"), sort_keys=False, allow_unicode=True)
    print(open(sys.argv[2]).read())
