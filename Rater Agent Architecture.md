# Rater Agent Architecture

User PDF upload karta hai, LLM sirf facts nikalta hai, baaki sab kaam normal code karta hai: sheet chunna, mapping, lookup, citations aur decision trace. Result aur history database mein save hoti hai.

## Overall flow

Frontend Deterministic code (koi LLM nahi) LLM step Persistent storage Static source / external

Solid arrow = request ka flow. Dashed arrow = data read karna (grid index se, ya history DB se).

## Step by step kya hota hai

| # | Step | Kaun karta hai | Kya kaam | Output |
| --- | --- | --- | --- | --- |
| 0 | Upload | Code | PDF validate karo (type, size), SHA-256 nikalo, object storage mein save karo, DB mein row banao `status=processing`. | `analysis_id` |
| 1 | Facts extract | LLM | PDF ka text (ya scanned ho to page images) LLM ko do. Fixed JSON schema mein facts maango, har fact ke saath page number. Jo fact nahi mila, wahan `null`, andaza nahi. | Raw facts JSON |
| 2 | Validate + normalise | Code | Schema check, `UP78FZ1372` se `UP78`, CC number banao, insurer = previous insurer ho to `renewal`. Galat manufacture year (jaise `0001-01-01`) ko `null` + flag karo. Zaroori fact missing ho to yahin ruk jao. | Clean facts + flags |
| 3 | Route sheet | Code | `routing.yaml` se vehicle class + policy type match karo. Match nahi to `unsupported`. | Rate sheet + RTO sheet ka naam |
| 4 | Map to grid keys | Code | RTO se cluster (RTO mapping sheet), fuel + CC se segment (jaise `Petrol>1000`), age se age band. Har mapping ka cell citation save karo. | Grid keys + citations |
| 5 | Lookup + footnote | Code | Keys se row dhundo. Koi row nahi: `unsupported`. Ek se zyada: `ambiguous`. Note column mein decline/exclusion ho to apply karo. | OD/TP rate + rate cell |
| 6 | Result banao | Code | Status, OD/TP (SATP mein OD = *not applicable*), citations, confidence + reason, ordered trace. DB mein save, UI ko return. | Final JSON |

Poore pipeline mein LLM sirf **Step 1** mein hai. Rate ka number kabhi LLM se nahi aata, isliye result reproducible aur testable rehta hai.

## Result ka structure (API response)

```
{
  "analysis_id": "a_01H...",
  "status": "resolved",                      // resolved | unsupported | ambiguous
  "facts": {
    "insurer": {"value": "Go Digit General Insurance Ltd", "source": "policy.pdf p.1"},
    "policy_type": {"value": "standalone_tp", "source": "policy.pdf p.1"},
    "rto": {"value": "UP78", "source": "policy.pdf p.1"},
    "fuel": {"value": "Petrol", "source": "policy.pdf p.1"},
    "cc": {"value": 1086, "source": "policy.pdf p.1"},
    "mfg_year": {"value": null, "flag": "invalid_in_pdf"}
  },
  "rates": {
    "od": {"applicable": false, "reason": "stand-alone TP"},
    "tp": {"applicable": true, "percent": 29.5, "cell": "4W SATP!E293"}
  },
  "citations": [
    {"step": "rto_to_cluster", "file": "grid.xlsx", "sheet": "4W  RTO", "range": "B1609:C1609"},
    {"step": "rate_lookup",    "file": "grid.xlsx", "sheet": "4W SATP", "range": "B293:E293"},
    {"step": "footnote_check", "file": "grid.xlsx", "sheet": "4W SATP", "range": "F289:F293", "result": "no note"}
  ],
  "confidence": {"level": "medium_high", "reason": "Path saaf, lekin column ka naam 'Max CD2' hai"},
  "trace": ["1. Policy: stand-alone TP ...", "2. UP78 to cluster UP_Bad ...", "3. ..."]
}
```

## Kab kya status dena hai

| Status | Kab | Example |
| --- | --- | --- |
| resolved | Route mila, har mapping ek hi jawab de, lookup mein theek ek row mili, footnote se decline nahi. | Go Digit SATP, UP78, Petrol, 1086 cc |
| ambiguous | Zaroori fact missing ya unclear, ya do rows match, ya value boundary pe hai. | CC exactly 1000, ya policy type PDF mein saaf nahi |
| unsupported | Is workbook mein us case ki sheet ya row hi nahi, ya footnote ne decline bola. | Private car comprehensive (agar koi sheet na mile) |

## History restart ke baad bhi kaise bachegi

### Kahan kya save hota hai

- **PDF:** object storage (S3 / R2 / Supabase Storage), container ki disk pe nahi.
- **Analysis:** Postgres mein, result JSON, trace aur status ke saath.
- **Grid files:** repo / image ke saath, read-only. Result mein file ka version hash bhi save karo.

### Kyun survive karega

- App stateless hai. Restart ya redeploy pe kuch local disk pe nahi khoya.
- History har user ke `user_id` se judi hai, to logout/login ke baad bhi wahi list dikhegi.
- Frontend refresh pe `GET /analyses` se list dobara laata hai, browser storage pe depend nahi.

README mein ye teen cheezein zaroor likho: PDF kahan store hai, analysis kahan store hai, aur restart ke baad history wapas kaise aati hai. Challenge mein ye explicitly maanga gaya hai.

## Suggested stack

### Frontend

Next.js ya simple React (Vite). Pages: upload, result detail, history list.

### Backend

Python FastAPI. Grid ke kaam ke liye `openpyxl` / `pandas`, PDF ke liye `pdfplumber`, validation ke liye `pydantic`.

### Storage

Supabase (Postgres + Storage + Auth ek jagah) sabse aasan. Alternative: Neon + Cloudflare R2.

### Hosting

Frontend Vercel pe, backend Render / Fly.io / Railway pe. Dono ka disk temporary maano.

## Build karne ka order

| # | Kya banana hai | Kyun is order mein |
| --- | --- | --- |
| 1 | Grid index + lookup module (Steps 3 to 6) CLI se | Yahi core hai, aur bina LLM ke test ho sakta hai. Go Digit case se 29.5% ki pushti. |
| 2 | LLM extraction (Step 1) + validation (Step 2) | Fixed schema aur null-policy, taki galat fact chupchap na ghuse. |
| 3 | API + Postgres + object storage | History persistence pehle hi pakki kar lo. |
| 4 | Frontend: upload, result, history | Ab backend ready hai, UI sirf dikhata hai. |
| 5 | Tests: unit tests mapping pe, 4 sample policies pe end-to-end | Hard-code nahi, naye policies pe bhi chalna chahiye. |
| 6 | Deploy + README | Persistence ka explanation README mein. |