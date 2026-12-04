# Rater core: Steps 2-6 (facts in, commission rates out)

Takes the facts extracted from a motor policy and returns OD and TP commission percentages with citations,
confidence and a decision trace. **No LLM and no network are used in this part.** The LLM is only needed in
Step 1 (reading the PDF into the facts JSON), which lives outside this package.

```
Step 1  LLM extractor  ->  facts JSON            (not in this folder)
Step 2  normalize.py       clean facts, business type, vehicle age
Step 3  resolver.py        pick the adapter for the insurer
Step 4-5 adapters/*.py     map facts to grid keys, look up the row, check footnotes
Step 6  resolver.py        status, rates, citations, confidence, trace
```

## Quick start

```bash
pip install -r requirements.txt
python3 resolve_cli.py samples/go_digit_satp.json
python3 resolve_cli.py samples/reliance_comprehensive.json --json
python3 -m pytest -q
```

From Python: `from raterkit import resolve; result = resolve(facts_dict)`.

## Extract facts from a policy PDF

`extractor.py` reads each PDF page with `pdfplumber`; pages without a usable text layer are rendered
at 130 dpi and sent to the configured vision-capable LLM. It returns `facts`, page-level `evidence`,
and `flags`. Evidence is returned as a list of `{field, page, text}` objects; the backend converts it
to a field-keyed object before saving. Missing evidence is reported as a
`{"type": "missing_evidence", "fields": [...]}` flag rather than failing extraction; unknown or
duplicate evidence fields still fail validation. It does not import `raterkit` or calculate
rates/business type.

The extractor uses Google's Gemini SDK. Configure the Gemini API key and model through environment
variables (credentials are never stored in the source). When run from the project, the extractor
loads the root `.env` file itself; explicitly set operating-system/deployment environment variables
take precedence. `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) and `GEMINI_MODEL` are the standard settings.
Extractor-specific settings can override them:

```bash
GEMINI_MODEL=gemini-2.5-flash
GEMINI_API_KEY=<gemini-api-key>
# Optional overrides:
EXTRACTOR_LLM_MODEL=gemini-2.5-flash
EXTRACTOR_LLM_API_KEY=<gemini-api-key>
# Set false to disable failed-response logging (responses may contain policy PII):
# EXTRACTOR_LOG_LLM_RESPONSE=false
```

Gemini API exceptions are logged separately with a traceback and model/attempt details. Schema or
evidence validation failures are logged with the validation details, traceback, and the failed Gemini
response (truncated to 20,000 characters; API-key/token-like values are redacted). Failed-response
logging is on by default to help diagnose extraction failures and may include policy data; set
`EXTRACTOR_LOG_LLM_RESPONSE=false` to disable it, especially in production.

```python
from extractor import extract_policy
from raterkit import resolve

extraction = extract_policy("path/to/policy.pdf")
result = resolve(extraction["facts"])
```

The four real-provider tests run when a Gemini API key and the corresponding policy PDFs
are available. By default they look for PDFs named after the sample JSON files in `samples/`;
override each path with `EXTRACTOR_SAMPLE_<SAMPLE_NAME>_PDF`.

## What the four samples give

| Sample | Status | Result |
|---|---|---|
| `go_digit_satp.json` | resolved | TP 29.5% (`4W SATP!E293`), OD not applicable |
| `tata_aig_satp.json` | resolved | TP 38% (all 7 vehicle types agree, `Pvtcar!V511:V535`), OD not applicable |
| `reliance_comprehensive.json` | ambiguous | fuel is not on the policy: Petrol/CNG 7.5% or 11.875%, Diesel/EV 0% or 4.75% (CC 999 rule) |
| `hdfc_ergo_comprehensive.json` | ambiguous | broker GWP slab unknown: 15 / 17.5 / 20 / 22 / 23% (fuel does not matter) |

## How a missing fact is handled

An adapter never picks one value for a missing fact. It enumerates every possible value, looks each up in the grid,
and `core.reduce_candidates` keeps only the unknowns that change the rate:

* all candidates give the same percent -> `resolved`, and the unknowns that did not matter are listed
  (`collapsed_unknowns`), e.g. Tata AIG vehicle type;
* candidates differ -> `ambiguous` with one `conditional_rates` entry per relevant assumption
  (`if fuel = Petrol, cc_rule = ...: 7.5%`);
* no candidate exists in the grid -> `unsupported`.

A fact that cannot be enumerated (no RTO at all) returns `ambiguous` with `missing_facts`, which is the point to ask
the reviewer a clarifying question.

## Input facts (what the extractor must return)

Plain values, `null` when the policy does not say. Never guess from the model name.

`insurer, previous_insurer, vehicle_class (private_car), policy_type, make, model, fuel, registration_number,
rto_code, rto_location, cc, mfg_year, reg_year, policy_start (YYYY-MM-DD), ncb_percent (discount applied now),
addons[], premium{}`. Optional: `is_brand_new`, `broker_gwp_slab`, `grid_vehicle_type`.

## Result

`status (resolved|ambiguous|unsupported)`, `rates.od` / `rates.tp` (each `applicability` = applicable |
not_applicable | not_published, then `percent` or `conditional_rates`), `citations` (xlsx: file, sheet, range;
pdf: file, page, table, row, column), `confidence {level, reason}`, `warnings`, `missing_facts`, `trace`, `facts`,
`grid {file, sha256}`. See `samples/` and run with `--json`.

## Adding an insurer

1. Add its grid to `raters/` and one line in `config/raters.yaml`.
2. Write `raterkit/adapters/<insurer>.py` with `resolve(facts, ctx) -> {"od": comp, "tp": comp, "grid": info}` using
   `Cand`, `comp_from_candidates` and `xl_cite` from `core.py`; register it in `adapters/__init__.py` and in
   `normalize.INSURER_KEYS`.
3. Add a sample facts file and tests.

PDF or image grids are digitised once into JSON (see `tools/digitize_hdfc.py`, which checks every number against the
PDF text) and then read like any other table.

## Assumptions and known limits (read before trusting a number)

* **Go Digit:** the rate column is called `Max CD2` and is read as the maximum TP brokerage percent. The workbook has
  no insurer name on that sheet. Only private-car SATP is supported; the workbook has no comprehensive sheet.
  A decline footnote anywhere in the cluster makes the result ambiguous (conservative).
* **Tata AIG:** the workbook has no RTO-to-cluster table, so the cluster is matched from the RTO Location label printed
  on the policy. It has no model-to-type table, so all vehicle types are checked. Base commission only (GWP rule is
  extra). Only SATP rows are wired up; Package/SAOD rows are not yet checked against a sample policy.
* **Reliance:** `config/reliance_region_map.yaml` (Region_City -> grid row) is ours, not the workbook's; entries marked
  `inferred` need review, and four regions (Chandigarh, Dehradun, Uttarakhand, Pondicherry) have no row and return
  `unsupported`. The "5% lesser for < 1000 CC" note is shown both ways (5 points, 5% of the rate). CNG is read as the
  "Bifuel" column. Add-on adjustments (+2.5% Tyre/RTI, -2.5% stand-alone ZD) are shown as warnings, not applied.
* **HDFC Ergo:** the "Category" slab is the broker's GWP, so it is never taken from one policy's premium. Grid is
  effective from 1 Feb 2025. RTO state prefix -> zone follows the PDF's state table; Karnataka, Gujarat and Assam are
  split by the city on the policy (all parts are checked when the city is missing).
* Vehicle age is year-level (manufacture year, else registration year), so it is a range.
* Rates that read 0 in a grid are reported as 0 with a warning, because the grids do not say whether 0 means "no
  commission" or "declined".

`legacy/` holds the first CLI (Go Digit only) and the sheet-profiling scripts; they are superseded by this package.
