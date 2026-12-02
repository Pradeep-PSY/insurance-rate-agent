"""pytest tests for Steps 2-6.  Run from the project root:  python3 -m pytest -q

Expected values in these tests were read from the grid files by hand (cell references in comments);
the code under test never contains them.
"""
import json
import os

import pytest

from raterkit import resolve
from raterkit.normalize import canon_rto, insurer_key, norm_insurer, normalize

SAMPLES = os.path.join(os.path.dirname(__file__), "..", "samples")


def sample(name, **over):
    d = json.load(open(os.path.join(SAMPLES, name + ".json")))
    d.update(over)
    return d


def pcts(comp):
    return sorted({r["percent"] for r in comp["conditional_rates"]})


def by(comp, key):
    """conditional rates grouped by one assumption key -> {value: [percents]}"""
    out = {}
    for r in comp["conditional_rates"]:
        out.setdefault(r["if"].get(key), []).append(r["percent"])
    return out


# ----------------------------------------------------------------- the four supplied samples
def test_go_digit_satp_resolved():
    r = resolve(sample("go_digit_satp"))
    assert r["status"] == "resolved"
    assert r["rates"]["od"]["applicability"] == "not_applicable"          # not 0%
    assert r["rates"]["tp"]["percent"] == 29.5                            # 4W SATP!E293 = 0.295
    assert any(c.get("rate_cell") == "E293" for c in r["citations"])
    assert any(c["sheet"] == "4W  RTO" and c["range"] == "B1609:C1609" for c in r["citations"])
    assert r["facts"]["business_type"] == "renewal"
    assert r["facts"]["mfg_year"] is None                                 # 0001-01-01 is rejected
    assert r["confidence"]["level"] == "medium_high"


def test_tata_aig_satp_resolved_even_though_vehicle_type_unknown():
    r = resolve(sample("tata_aig_satp"))
    assert r["status"] == "resolved"
    assert r["rates"]["tp"]["percent"] == 38                              # Pvtcar!V511..V535 all 0.38
    assert r["rates"]["tp"]["collapsed_unknowns"] == ["vehicle_type"]
    assert r["rates"]["od"]["applicability"] == "not_applicable"
    assert r["facts"]["business_type"] == "renewal"                       # 'CO.LTD.' == 'Company Limited'


def test_reliance_comprehensive_lists_rates_per_fuel():
    r = resolve(sample("reliance_comprehensive"))
    od = r["rates"]["od"]
    assert r["status"] == "ambiguous"
    assert od["depends_on"] == ["fuel", "cc_rule"]
    f = by(od, "fuel")
    assert sorted(f["Petrol"]) == [7.5, 11.875]       # C13 = 12.5, CC 999 < 1000: minus 5 points / minus 5%
    assert sorted(f["CNG"]) == [7.5, 11.875]          # CNG read as the Petrol/Bifuel column
    assert sorted(f["Diesel"]) == [0, 4.75]           # D13 = 5
    assert sorted(f["EV"]) == [0, 4.75]
    assert r["rates"]["tp"]["applicability"] == "not_published"


def test_hdfc_comprehensive_only_slab_is_unknown():
    r = resolve(sample("hdfc_ergo_comprehensive"))
    od = r["rates"]["od"]
    assert r["status"] == "ambiguous"
    assert od["depends_on"] == ["broker_gwp_slab"]                        # fuel does not matter for NCB in Zone 2
    assert "fuel" in od["collapsed_unknowns"]
    got = {r_["if"]["broker_gwp_slab"]: r_["percent"] for r_ in od["conditional_rates"]}
    assert got == {"<10k": 15, ">10-50k": 17.5, ">50k-1L": 20, ">1L-2L": 22, ">2L": 23}   # Zone 2, Package
    assert r["facts"]["business_type"] == "rollover"                      # previous insurer is Tata AIG
    # the policy's own OD premium (8053 -> '<10k') must NOT be used to pick a slab
    assert len(od["conditional_rates"]) == 5


# ----------------------------------------------------------------- Go Digit edge cases
def test_go_digit_cc_exactly_1000_is_ambiguous():
    r = resolve(sample("go_digit_satp", cc=1000))
    tp = r["rates"]["tp"]
    assert r["status"] == "ambiguous" and tp["depends_on"] == ["cc_band"]
    assert pcts(tp) == [15, 29.5]                                          # Petrol<1000 vs Petrol>1000


def test_go_digit_fuel_missing_lists_each_fuel():
    r = resolve(sample("go_digit_satp", fuel=None))
    tp = r["rates"]["tp"]
    assert r["status"] == "ambiguous" and tp["depends_on"] == ["fuel"]
    assert {x["if"]["fuel"]: x["percent"] for x in tp["conditional_rates"]}["Petrol"] == 29.5


def test_go_digit_comprehensive_is_unsupported():
    r = resolve(sample("go_digit_satp", policy_type="comprehensive"))
    assert r["status"] == "unsupported"


def test_go_digit_age_split_needs_age():
    base = dict(registration_number="AN01AB1234", fuel="Diesel", cc=1200, reg_year=None, mfg_year=None)
    r = resolve(sample("go_digit_satp", **base))
    assert r["status"] == "ambiguous" and r["rates"]["tp"]["depends_on"] == ["age_band"]
    young = resolve(sample("go_digit_satp", **{**base, "mfg_year": 2022}))
    old = resolve(sample("go_digit_satp", **{**base, "mfg_year": 2012}))
    assert young["rates"]["tp"]["percent"] == 20 and old["rates"]["tp"]["percent"] == 46   # E10 / E11


def test_go_digit_decline_footnote_blocks_a_single_number():
    r = resolve(sample("go_digit_satp", registration_number="AP09AB1234", cc=800, mfg_year=2010))
    assert r["status"] == "ambiguous" and "declined" in r["reason"].lower()


def test_go_digit_unknown_rto_is_unsupported():
    assert resolve(sample("go_digit_satp", registration_number="ZZ99AB1234"))["status"] == "unsupported"


# ----------------------------------------------------------------- Tata AIG edge cases
def test_tata_missing_rto_location_asks_for_it():
    r = resolve(sample("tata_aig_satp", rto_location=None))
    assert r["status"] == "ambiguous" and r["missing_facts"] == ["rto_location"]


def test_tata_unknown_business_type_matters():
    r = resolve(sample("tata_aig_satp", previous_insurer=None))
    assert r["status"] == "ambiguous" and "business_type" in r["rates"]["tp"]["depends_on"]


def test_tata_brand_new_is_20_percent_for_cng_compact_but_type_matters():
    r = resolve(sample("tata_aig_satp", previous_insurer=None, is_brand_new=True, grid_vehicle_type="Compact"))
    assert r["status"] == "resolved" and r["rates"]["tp"]["percent"] == 20          # Pvtcar!V9


def test_tata_package_is_unsupported_for_now():
    assert resolve(sample("tata_aig_satp", policy_type="comprehensive"))["status"] == "unsupported"


# ----------------------------------------------------------------- Reliance edge cases
def test_reliance_petrol_over_1000cc_resolves():
    r = resolve(sample("reliance_comprehensive", fuel="Petrol", cc=1200))
    assert r["status"] == "resolved" and r["rates"]["od"]["percent"] == 12.5          # C13


def test_reliance_diesel_over_1000cc_resolves():
    r = resolve(sample("reliance_comprehensive", fuel="Diesel", cc=1200))
    assert r["rates"]["od"]["percent"] == 5                                            # D13


def test_reliance_petrol_under_1000cc_only_cc_rule_is_open():
    r = resolve(sample("reliance_comprehensive", fuel="Petrol"))
    od = r["rates"]["od"]
    assert od["depends_on"] == ["cc_rule"] and pcts(od) == [7.5, 11.875]


def test_reliance_duplicate_rto_same_row_collapses():
    r = resolve(sample("reliance_comprehensive", registration_number="AP24AB1234", fuel="Petrol", cc=1200))
    assert r["status"] == "resolved" and r["rates"]["od"]["percent"] == 15             # row 8 either way
    assert "region" in r["rates"]["od"]["collapsed_unknowns"]


def test_reliance_duplicate_rto_different_rows_is_ambiguous():
    r = resolve(sample("reliance_comprehensive", registration_number="WB36AB1234", fuel="Petrol", cc=1200))
    od = r["rates"]["od"]
    assert r["status"] == "ambiguous" and od["depends_on"] == ["region"]
    assert pcts(od) == [15, 22.5]                                                      # West Bengal vs Kolkata


def test_reliance_unmapped_region_is_unsupported():
    r = resolve(sample("reliance_comprehensive", registration_number="UK07AB1234"))
    assert r["status"] == "unsupported" and "no row" in r["reason"]


def test_reliance_standalone_tp_is_zero_with_warning():
    r = resolve(sample("reliance_comprehensive", policy_type="standalone_tp", fuel="Petrol"))
    assert r["rates"]["tp"]["percent"] == 0 and r["rates"]["od"]["applicability"] == "not_applicable"
    assert any("0" in w for w in r["warnings"])


def test_reliance_brand_new_is_unsupported():
    assert resolve(sample("reliance_comprehensive", is_brand_new=True, previous_insurer=None))["status"] == "unsupported"


# ----------------------------------------------------------------- HDFC Ergo edge cases
def test_hdfc_slab_supplied_resolves():
    r = resolve(sample("hdfc_ergo_comprehensive", broker_gwp_slab=">1L-2L"))
    assert r["status"] == "resolved" and r["rates"]["od"]["percent"] == 22


def test_hdfc_no_ncb_diesel_uses_nncb_column():
    r = resolve(sample("hdfc_ergo_comprehensive", fuel="Diesel", ncb_percent=0, broker_gwp_slab=">50k-1L"))
    assert r["rates"]["od"]["percent"] == 12                                           # Zone 2 Package Non-Petrol N-NCB


def test_hdfc_ncb_unknown_diesel_depends_on_ncb():
    r = resolve(sample("hdfc_ergo_comprehensive", fuel="Diesel", ncb_percent=None, broker_gwp_slab=">50k-1L"))
    assert r["rates"]["od"]["depends_on"] == ["ncb"] and pcts(r["rates"]["od"]) == [12, 20]


def test_hdfc_satp_is_unsupported():
    assert resolve(sample("hdfc_ergo_comprehensive", policy_type="standalone_tp"))["status"] == "unsupported"


def test_hdfc_karnataka_city_decides_zone():
    base = dict(registration_number="KA01AB1234", fuel="Petrol", broker_gwp_slab="<10k")
    bang = resolve(sample("hdfc_ergo_comprehensive", rto_location="BENGALURU", **base))
    mys = resolve(sample("hdfc_ergo_comprehensive", rto_location="MYSORE", **base))
    unknown = resolve(sample("hdfc_ergo_comprehensive", rto_location=None, **base))
    assert bang["rates"]["od"]["percent"] == 17.5            # Zone 1
    assert mys["rates"]["od"]["percent"] == 15               # Zone 2
    assert unknown["status"] == "ambiguous" and unknown["rates"]["od"]["depends_on"] == ["region"]


# ----------------------------------------------------------------- generic
def test_unknown_insurer_is_unsupported():
    r = resolve(sample("go_digit_satp", insurer="Some Other General Insurance Ltd"))
    assert r["status"] == "unsupported" and "No commission grid" in r["reason"]


def test_every_result_has_the_required_fields():
    for name in ("go_digit_satp", "tata_aig_satp", "reliance_comprehensive", "hdfc_ergo_comprehensive"):
        r = resolve(sample(name))
        for k in ("status", "rates", "citations", "confidence", "trace", "facts", "warnings"):
            assert k in r, (name, k)
        assert r["trace"] and r["citations"] and r["confidence"]["reason"]
        json.dumps(r)                                         # must be JSON serialisable


def test_normalizer_helpers():
    assert norm_insurer("TATA AIG GENERAL INSURANCE CO.LTD.") == norm_insurer("Tata AIG General Insurance Company Limited")
    assert insurer_key("Go Digit General Insurance Limited") == "go_digit"
    assert canon_rto("UP78FZ1372") == "UP78" and canon_rto("HR-26-FB-8239") == "HR26"
    assert canon_rto("DL 9C AB 2893") == "DL09" and canon_rto(None, "UP-78") == "UP78"
    assert normalize({"insurer": "A Ltd", "previous_insurer": "B Ltd"}).business_type == "rollover"
    assert normalize({"insurer": "A Ltd"}).business_type == "unknown"
    assert normalize({"fuel": "petrol + CNG bi-fuel"}).fuel == "Bifuel"
