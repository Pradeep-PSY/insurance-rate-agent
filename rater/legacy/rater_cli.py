"""Steps 3-6 CLI: route -> map -> lookup + footnote -> result.  Koi LLM nahi.

Example:
  python3 rater_cli.py --xlsx grid.xlsx --vehicle-class private_car --policy-type standalone_tp \
      --rto UP78FZ1372 --fuel Petrol --cc 1086
Abhi sirf '4W SATP' sheet ka lookup implemented hai (wahi verified hai).
"""
import argparse, json, re, sys
import openpyxl
from router import route

def norm(s):
    return re.sub(r"\s+", " ", str(s)).strip().upper() if s is not None else ""

def norm_rto(raw):
    m = re.match(r"^\s*([A-Za-z]{2})[\s-]*0*(\d{1,2})", raw or "")
    return f"{m.group(1).upper()}{int(m.group(2)):02d}" if m else None

def find_cols(ws, header_row, wanted):
    """header text -> column letter (pehla match). wanted: {key: header_text}"""
    found = {}
    for c in ws[header_row]:
        h = norm(c.value)
        for k, w in wanted.items():
            if k not in found and h == norm(w):
                found[k] = c.column_letter
    return found

def result(status, trace, **kw):
    r = {"status": status, "trace": trace}
    r.update(kw)
    return r

def run(a):
    trace, cites = [], []
    facts = {"vehicle_class": a.vehicle_class, "policy_type": a.policy_type}
    # ---- Step 3: route
    rt = route(facts, a.routing)
    trace.append(f"Step 3: route({a.vehicle_class}, {a.policy_type}) -> {rt}")
    if rt["status"] != "routed":
        return result(rt["status"], trace, reason=rt["reason"])
    if rt["rate_sheet"] != "4W SATP":
        return result("unsupported", trace,
                      reason=f"'{rt['rate_sheet']}' ka lookup logic abhi implement nahi hai")
    wb = openpyxl.load_workbook(a.xlsx, data_only=True)
    cfg = {"rate_sheet": rt["rate_sheet"], "rto_sheet": rt["rto_map_sheet"], "rto_col": rt["rto_map_column"]}

    # ---- Step 4a: RTO -> cluster
    rto = norm_rto(a.rto)
    if not rto:
        return result("ambiguous", trace, reason=f"RTO '{a.rto}' samajh nahi aaya")
    trace.append(f"Step 4a: RTO '{a.rto}' normalise -> {rto}")
    ws_r = wb[cfg["rto_sheet"]]
    hdr = 2
    cols = find_cols(ws_r, hdr, {"rto": "RTO Code", "cluster": cfg["rto_col"]})
    if len(cols) < 2:
        return result("unsupported", trace, reason=f"RTO sheet mein columns nahi mile: {cols}")
    hits = [r for r in range(hdr + 1, ws_r.max_row + 1) if norm(ws_r[f"{cols['rto']}{r}"].value) == rto]
    if not hits:
        return result("unsupported", trace, reason=f"RTO {rto} '{cfg['rto_sheet']}' mein nahi hai")
    clusters = {norm(ws_r[f"{cols['cluster']}{r}"].value) for r in hits}
    if len(clusters) > 1:
        return result("ambiguous", trace, reason=f"RTO {rto} ke multiple clusters: {clusters}")
    row = hits[0]
    cluster_raw = ws_r[f"{cols['cluster']}{row}"].value
    cluster = norm(cluster_raw)
    cites.append({"step": "rto_to_cluster", "sheet": cfg["rto_sheet"],
                  "range": f"{cols['rto']}{row}:{cols['cluster']}{row}"})
    trace.append(f"Step 4a: {cfg['rto_sheet']}!{cols['rto']}{row} {rto} -> column '{cfg['rto_col']}' = {cluster_raw}")

    # ---- Step 4b: rate sheet ki us cluster ki rows
    ws = wb[cfg["rate_sheet"]]
    hdr2 = 2
    c = find_cols(ws, hdr2, {"cluster": "Cluster", "segment": "Segment", "age": "Age",
                             "rate": "Max CD2", "note": "Note"})
    rows = [r for r in range(hdr2 + 1, ws.max_row + 1) if norm(ws[f"{c['cluster']}{r}"].value) == cluster]
    if not rows:
        return result("unsupported", trace, reason=f"Cluster '{cluster_raw}' rate sheet mein exact naam se nahi mila")
    segs = {r: norm(ws[f"{c['segment']}{r}"].value) for r in rows}
    ages = {r: norm(ws[f"{c['age']}{r}"].value) for r in rows}
    notes = {r: ws[f"{c['note']}{r}"].value for r in rows if ws[f"{c['note']}{r}"].value}
    fuel = norm(a.fuel)
    if not any(s.startswith(fuel) for s in segs.values()):
        return result("unsupported", trace, reason=f"Fuel '{a.fuel}' ka cluster '{cluster_raw}' mein koi segment nahi")
    fuel_rows = [r for r in rows if segs[r].startswith(fuel)]
    labels = {segs[r] for r in fuel_rows}
    # segment label chuno
    if labels == {fuel}:
        seg = fuel
    else:
        lim = {"PETROL": 1000, "CNG": 1000, "DIESEL": 1500}.get(fuel)
        if lim is None:
            return result("unsupported", trace, reason=f"Fuel '{a.fuel}' ke liye CC band rule nahi hai")
        if a.cc == lim:
            return result("ambiguous", trace,
                          reason=f"CC exactly {lim}: grid ke '<{lim}' aur '>{lim}' labels mein ye value nahi aati")
        seg = f"{fuel}<{lim}" if a.cc < lim else f"{fuel}>{lim}"
    trace.append(f"Step 4b: fuel={a.fuel}, cc={a.cc} -> segment '{seg}'")
    seg_rows = [r for r in fuel_rows if segs[r] == seg]
    if not seg_rows:
        return result("unsupported", trace, reason=f"Segment '{seg}' cluster '{cluster_raw}' mein nahi hai")

    # ---- Step 4c: age
    if len(seg_rows) == 1 and ages[seg_rows[0]] == "ALL":
        pick = seg_rows[0]
        trace.append("Step 4c: age band 'All', age ki zarurat nahi")
    else:
        if a.age_years is None:
            return result("ambiguous", trace,
                          reason=f"Is segment mein age ke hisaab se rates alag hain ({sorted(ages[r] for r in seg_rows)}), par vehicle age nahi di")
        if a.age_years == 10:
            return result("ambiguous", trace, reason="Age exactly 10: grid ke '<10' aur '>10' mein ye value nahi aati")
        want = "<10" if a.age_years < 10 else ">10"
        m = [r for r in seg_rows if ages[r] == want]
        if len(m) != 1:
            return result("ambiguous", trace, reason=f"Age band '{want}' ke liye {len(m)} rows mili")
        pick = m[0]
        trace.append(f"Step 4c: age={a.age_years} -> band '{want}'")

    # ---- Step 5: lookup + footnote
    rate = ws[f"{c['rate']}{pick}"].value
    cites.append({"step": "rate_lookup", "sheet": cfg["rate_sheet"],
                  "range": f"{c['cluster']}{pick}:{c['rate']}{pick}", "rate_cell": f"{c['rate']}{pick}"})
    trace.append(f"Step 5: {cfg['rate_sheet']}!{c['rate']}{pick} (cluster={cluster_raw}, segment={seg}, age={ages[pick]}) = {rate}")
    warns = []
    decl = {r: t for r, t in notes.items() if "declin" in str(t).lower()}
    if decl:
        for r, t in decl.items():
            cites.append({"step": "footnote", "sheet": cfg["rate_sheet"], "range": f"{c['note']}{r}", "text": t})
        trace.append("Step 5: footnote (decline) mila: " + "; ".join(f"{c['note']}{r}='{t}'" for r, t in decl.items()))
        return result("ambiguous", trace, citations=cites,
                      reason="Footnote mein decline condition hai; policy ke saath manually check karo",
                      tp_candidate_percent=round(rate * 100, 3) if isinstance(rate, (int, float)) else rate)
    trace.append(f"Step 5: footnote check, cluster ki rows mein koi decline note nahi ({sorted(notes) or 'koi note nahi'})")
    if rate == 0:
        warns.append("Grid mein rate 0 hai: iska matlab 0% commission ya decline ho sakta hai, confirm karo")

    # ---- Step 6: result
    tp = {"applicable": True, "percent": round(rate * 100, 3), "cell": f"{cfg['rate_sheet']}!{c['rate']}{pick}"}
    od = {"applicable": False, "reason": "stand-alone TP policy"} if a.policy_type == "standalone_tp" else {"applicable": None}
    conf = "medium" if warns else "medium_high"
    return result("resolved", trace, rates={"od": od, "tp": tp}, citations=cites,
                  confidence={"level": conf, "reason": "Lookup path saaf hai; column ka naam 'Max CD2' hai, 'commission' nahi (assumption)"},
                  warnings=warns)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--xlsx", required=True)
    p.add_argument("--routing", default=None)
    p.add_argument("--vehicle-class", required=True)
    p.add_argument("--policy-type", required=True)
    p.add_argument("--rto", required=True)
    p.add_argument("--fuel", required=True)
    p.add_argument("--cc", required=True, type=int)
    p.add_argument("--age-years", type=int, default=None)
    p.add_argument("--json", action="store_true", help="poora JSON print karo")
    a = p.parse_args()
    r = run(a)
    if a.json:
        print(json.dumps(r, indent=2, ensure_ascii=False)); return
    print("STATUS:", r["status"].upper())
    if "reason" in r: print("REASON:", r["reason"])
    if "rates" in r:
        print("OD:", r["rates"]["od"]); print("TP:", r["rates"]["tp"])
    if "confidence" in r: print("CONFIDENCE:", r["confidence"])
    for w in r.get("warnings", []): print("WARNING:", w)
    print("\nTRACE:"); [print(" ", t) for t in r["trace"]]
    if r.get("citations"):
        print("\nCITATIONS:"); [print(" ", x) for x in r["citations"]]

if __name__ == "__main__":
    main()
