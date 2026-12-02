"""Excel ki har sheet ka deterministic profile banata hai (koi LLM nahi).
Usage: python3 profile_sheets.py <xlsx> <out.json>
"""
import sys, json, re
import openpyxl

def find_header_row(ws, scan=12):
    """Pehli aisi row jisme >=3 non-empty string cells hon, wahi header maani jayegi."""
    for r in ws.iter_rows(min_row=1, max_row=scan):
        strs = [c for c in r if isinstance(c.value, str) and c.value.strip()]
        if len(strs) >= 3:
            return r[0].row
    return 1

def profile_sheet(ws):
    hdr_row = find_header_row(ws)
    headers = {}
    for c in ws[hdr_row]:
        if c.value is not None and str(c.value).strip():
            headers[c.column_letter] = str(c.value).strip()
    # categorical columns: unique values sample
    cols = {}
    for letter, name in headers.items():
        vals = []
        for row in ws.iter_rows(min_row=hdr_row + 1, min_col=openpyxl.utils.column_index_from_string(letter),
                                max_col=openpyxl.utils.column_index_from_string(letter)):
            v = row[0].value
            if isinstance(v, str) and v.strip():
                vals.append(v.strip())
        uniq = sorted(set(vals))
        cols[letter] = {"header": name, "n_text": len(vals), "n_unique": len(uniq),
                        "sample": uniq[:12]}
    # notes: text with decline / not applicable etc.
    notes = []
    for row in ws.iter_rows(min_row=hdr_row + 1):
        for c in row:
            if isinstance(c.value, str) and re.search(r"declin|not applicable|only|except|exclud", c.value, re.I):
                notes.append({"cell": c.coordinate, "text": c.value[:160]})
    # keyword blob for classification
    blob = " ".join([ws.title] + list(headers.values()) +
                    [s for c in cols.values() for s in c["sample"]]).lower()
    return {"sheet": ws.title, "dimensions": ws.dimensions, "header_row": hdr_row,
            "headers": headers, "columns": cols, "n_notes": len(notes),
            "notes_sample": notes[:5], "_blob": blob}

if __name__ == "__main__":
    wb = openpyxl.load_workbook(sys.argv[1], data_only=True)
    out = [profile_sheet(ws) for ws in wb]
    json.dump(out, open(sys.argv[2], "w"), ensure_ascii=False, indent=1)
    for p in out:
        print(f"{p['sheet']!r:42} hdr_row={p['header_row']:<3} headers={list(p['headers'].values())[:7]}")
