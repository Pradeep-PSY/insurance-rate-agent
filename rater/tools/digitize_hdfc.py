"""One-time digitisation of 'Pvt_Car_New_Grid_Eff_1st_Feb25_HDFC_ergo_1.pdf' (2 pages) into JSON.
Values were read from the PDF image and verified against the PDF text layer (pdftotext) by this script.
Re-run:  python3 tools/digitize_hdfc.py   (needs pdftotext)
"""
import json, re, subprocess, os

PDF = "raters/hdfc_ergo_Pvt_Car_Grid_Feb25.pdf"
SLABS = ["<10k", ">10-50k", ">50k-1L", ">1L-2L", ">2L"]
T = {  # zone -> product -> column -> five slab rates (percent)
 "1": {"package": {"petrol": [17.5,19.5,21,23,25], "non_petrol_ncb": [17.5,19.5,21,23,25], "non_petrol_nncb": [11,12,13,14,15]},
       "saod":    {"petrol": [17.5,19.5,21,23,25], "non_petrol_ncb": [15,16,17,18,20],       "non_petrol_nncb": [11,12,13,14,15]}},
 "2": {"package": {"petrol": [15,17.5,20,22,23],   "non_petrol_ncb": [15,17.5,20,22,23],     "non_petrol_nncb": [10,10,12,12,12.5]},
       "saod":    {"petrol": [15,17.5,20,22,23],   "non_petrol_ncb": [11,12,13,14,15],       "non_petrol_nncb": [10,10,10,10.5,10.5]}},
}
# (grid label, state label in the PDF, zone, page)
SZ = [
 ("Rest of Assam","ASSAM",1,1),("KAMRUP","ASSAM",1,1),("Nagaon","ASSAM",2,1),
 ("Bihar","BIHAR",1,1),("Jharkhand","JHARKHAND",1,1),("West Bengal","WEST BENGAL",1,1),
 ("Arunachal Pradesh","Arunachal Pradesh",1,1),("Chhattisgarh","Chhattisgarh",2,1),("Manipur","Manipur",1,1),
 ("Meghalaya","Meghalaya",1,1),("Mizoram","Mizoram",2,1),("Nagaland","Nagaland",1,1),("Odisha","Odisha",1,1),
 ("Sikkim","Sikkim",1,1),("Tripura","Tripura",1,1),("ANDHRA PRADESH","ANDHRA PRADESH",1,1),
 ("BANGALORE","KARNATAKA",1,1),("Rest of Karnataka","KARNATAKA",2,1),("ANDAMANS","TAMIL NADU",1,1),
 ("Rest of Tamil Nadu","TAMIL NADU",2,1),("Kerala","Kerala",2,1),("Telangana","Telangana",1,1),("GOA","GOA",1,1),
 ("AHMEDABAD","GUJARAT",1,1),("DADRA & NAGAR HAVELI","GUJARAT",1,1),("DAMAN","GUJARAT",1,1),("VADODARA","GUJARAT",1,1),
 ("Rest of Gujarat","GUJARAT",2,1),("Maharashtra","MAHARASHTRA",1,1),
 ("Haryana","Haryana",2,2),("Himachal Pradesh","Himachal Pradesh",2,2),("Punjab","Punjab",2,2),
 ("Uttar Pradesh","Uttar Pradesh",2,2),("Uttarakhand","Uttarakhand",2,2),("J&K","J&K",2,2),("NCR","NCR",2,2),
 ("Delhi","Delhi",1,2),("Chandigarh","Chandigarh",2,2),("Madhya Pradesh","Madhya Pradesh",2,2),("Rajasthan","Rajasthan",2,2),
]

def check_against_text():
    """Every rate printed in the PDF text must appear in our table, in the same order."""
    txt = subprocess.run(["pdftotext","-layout",PDF,"-"],capture_output=True,text=True).stdout
    printed = [float(x) for x in re.findall(r"(\d+\.\d+)%", txt)]
    ours = []
    for z in ("1","2"):
        for i in range(5):
            for prod in ("package","saod"):
                c = T[z][prod]
                # PDF row order: Package[Petrol, NonPetrol NCB, NonPetrol N-NCB], SAOD[same]
            row = []
            for prod in ("package","saod"):
                row += [T[z][prod]["petrol"][i], T[z][prod]["non_petrol_ncb"][i], T[z][prod]["non_petrol_nncb"][i]]
            ours += row
    assert printed == ours, f"mismatch\nprinted={printed}\nours   ={ours}"
    for lbl,_,_,_ in SZ:
        assert lbl.lower().split()[0].strip("&") in txt.lower() or lbl.lower() in txt.lower(), lbl
    return len(printed)

if __name__ == "__main__":
    n = check_against_text()
    out = {
      "source_file": os.path.basename(PDF), "effective_from": "2025-02-01", "pages": 2,
      "slabs": SLABS,
      "slab_basis": "Slab will be calculated basis comprehensive + SAOD GWP on PVT CAR (SATP premium is excluded for slab achievement)",
      "footnotes": ["*Non Petrol includes Diesel, CNG, LPG", "#New Business will be considered as NCB",
                    "# EV and Hybrid is to be considered in Petrol Grid"],
      "tables": T,
      "state_zone": [{"grid_label":a,"state":b,"zone":c,"page":d} for a,b,c,d in SZ],
    }
    json.dump(out, open("data/hdfc_ergo_grid_feb25.json","w"), indent=1, ensure_ascii=False)
    print(f"OK: {n} printed rates match the digitised table; wrote data/hdfc_ergo_grid_feb25.json")
