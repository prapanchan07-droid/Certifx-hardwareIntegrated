# CertifyX — Architecture & QA Handoff (pre-implementation)

Date: 2026-12-15 · Branch: `simulation-development` · Status: analysis only, no code changed, nothing committed.

## 0. Provenance — read first

- `BACKEND_ANALYSIS_HANDOFF.md` and `FRONTEND_ANALYSIS_HANDOFF.md` **do not exist** in the repo (searched the whole tree). Nothing here was cross-checked against them. Everything below comes from reading the code directly.
- If those files exist elsewhere, diff them against §1–§3 before implementation.
- Files read: `backend/app/{main.py, routers/academic.py, services/{base_verification,sslc_service,hsc_service}.py, decision/decision_engine.py, core/{qr_engine,official_verifier,report_generator}.py}`, `backend/tests/*`, `frontend/src/**`, `README.md`, `RECOVERY_REPORT.md`.
- Not read in depth: `ocr_engine.py`, `ai_engine.py`, `ml_engine/*`, parsers. Items marked **(unverified)** depend on them.
- `routers/citizen.py`, `identity.py`, `schemas/verification.py`, and the community/nativity/tc services are **empty files**. There is no Pydantic schema anywhere, so the response contract exists only implicitly in `build_response()`.

## 1. System shape (as-built)

```
React (Vite) --multipart--> POST /api/academic/{sslc|hsc} --> XxxVerificationService.verify()
   |                          load -> deskew/enhance -> QR -> OCR -> official lookup (HTTP)
   |                          -> AI/template tamper -> formula verdict -> run_ml (RF/XGB+CNN)
   |                          -> DecisionEngine (only if ml_block) -> JSON
   +--json--> POST /api/report -> reportlab PDF
```

State is stateless on the server; no DB, no persistence, no auth. Document types: SSLC full pipeline + ML; HSC pipeline without an ML verifier (`self.ml_verifier` never set, so `run_ml` no-ops). Health endpoint advertises `document_supported: ["SSLC"]` although HSC is routed.

## 2. API contract gaps

Success response (from `build_response`) — all fields are untyped dicts. Gaps, ordered by severity:

| # | Gap | Evidence | Impact | Recommended contract fix |
|---|-----|----------|--------|--------------------------|
| C1 | **`UNVERIFIED` is unreachable when ML is available.** The decision engine overwrites the verdict with GENUINE/SUSPICIOUS/FAKE even when `official_verification.status == "UNAVAILABLE"`. It can return GENUINE from `ai_score >= 0.70 and tamper_score <= 0.30` with no QR or official match at all. | `sslc_service.py` (decision overrides), `decision_engine.py` branch 3 | A certificate that was never checked against the board can display "GENUINE". Highest-risk defect. | Verdict must be a function of evidence class (see §4). Official-unavailable ⇒ `UNVERIFIED` regardless of ML. |
| C2 | HSC with no QR and no comparison returns `FAKE`/40; official-unavailable HSC likewise (`FAKE` when no QR, `SUSPICIOUS` when QR present). | `hsc_service.py` formula block | Same input class gets different verdicts on SSLC vs HSC. | One shared verdict policy in `BaseVerificationService`. |
| C3 | Error shape is inconsistent. Backend error → 200 with `final_decision:"ERROR"`, `official_verification:null`, `display_metadata:null`. SSLC re-raises `HTTPException` (413/400); HSC swallows it into a 200 ERROR. Frontend maps *every* non-2xx and network failure to the same "couldn't reach server" message. | `sslc_service.py` except-chain, `hsc_service.py`, `FileUploader.jsx networkErrorResult` | A 413 shows as "server unreachable"; HSC 413 is an ERROR with `extracted_metadata.error` = stack-level text (leaks internals). | Single error envelope `{status:"error", code, message, retryable}`; correct HTTP status; frontend switches on `code`. |
| C4 | **`/api/report` crashes on ERROR results**: `data.get("official_verification", {})` returns `None` (key present, value null), then `.get("status")` → AttributeError → 500. Frontend hides the Download button on ERROR, but the endpoint accepts any dict. | `report_generator.py:115`, `build_error_response` | Latent 500; also `Body(dict)` has no validation. | Pydantic request model; `or {}` guards; return 422 not 500. |
| C5 | `/api/report` re-accepts the full result JSON from the client. The report content is therefore **client-authored**, not server-attested. | `main.py download_report` | Anyone can POST `final_decision:"GENUINE"` and get an official-looking PDF. | Either sign results server-side (HMAC `result_id`) or stamp the PDF "generated from client-supplied data". Decide before report work. |
| C6 | `downloadReport` uses `import.meta.env.VITE_API_BASE_URL` with **no `|| ""` fallback**, unlike `verifyCertificate`. Unset env ⇒ URL `undefined/api/report`. | `api.js:16` | Report download broken in dev/prod unless env is set. | Reuse the same `API_BASE_URL` constant. |
| C7 | `doc_type_used` is injected **client-side** (`data.doc_type_used = ...`) and mutates the response. Backend never returns doc type; HSC `doc_type = "hsc"` vs SSLC `"SSLC"` is inconsistent. | `FileUploader.jsx`, services | Report PDF can't state doc type; if user toggles type after upload, label is stale-safe only by accident. | Backend returns `doc_type` (enum `SSLC|HSC`). |
| C8 | Field semantics are overloaded. `official_verification.status == "MATCHED"` means "comparison was computed", **not** that fields matched (score can be 0). `confidence_score` is shown as "`N% MATCH`" even for FAKE/SUSPICIOUS. `rf_probability` is P(genuine) (engine uses `1 - rf`) while `cnn_tamper_prob`, `tamper_probability` are P(tamper); UI draws them as same-polarity bars. | `build_response`, `VerdictStamp.jsx`, `VerificationMetrics.jsx` | Misleading display; a "FAKE, 95% MATCH" stamp is possible. | Rename: `status: COMPARED`; add `confidence_label`; normalise all model scores to one polarity (`*_tamper_prob`) or label axes explicitly. |
| C9 | `extracted_metadata` (OCR) and `display_metadata` (official-preferred) overlap; `display_metadata.source` is the only provenance flag, per-record not per-field. `display_metadata` merges with `or`, so an official empty value silently falls back to OCR. | `build_display_metadata` | Field shown as "Official record" may actually be OCR. | Per-field `{value, source}`. |
| C10 | HSC checks structure differs (`years`, `matched_year`) but is flattened to the same five `*_match` keys; `matched_year` is dropped by `build_response`. | `official_verifier._compare_hsc_records` | HSC users can't see which year matched. | Include `matched_year` in contract. |
| C11 | CORS: README tells deployers to set `ALLOWED_ORIGINS`, but `main.py` hard-codes `["*"]` with `allow_credentials=True`. | `main.py:15` | Config documented but not honoured. | Read env var; no wildcard with credentials. |
| C12 | `/` health lists only SSLC; no `/health` for HSC/ML/poppler/tesseract readiness; no versioned path (`/api/academic/...`). | `main.py` | Can't gate UI on capability. | Return per-doc-type capability map. |
| C13 | Upload type is validated only by file extension (`.pdf`) server-side and `file.type` client-side; no content sniffing; PDF only page 1 is read. | `base_verification.load_document` | Multi-page PDFs silently verify page 1; wrong-type files return generic error. | Validate magic bytes; surface "only page 1 checked". |
| C14 | Verification calls an external government site synchronously inside the request (`extract_official_data`), with sync `requests` inside `async def` and CPU-bound OCR/CV/CNN. | `official_verifier.py`, services | Blocks the event loop; one slow upload stalls all requests; no timeout contract visible to client. **(timeout value unverified)** | Run in threadpool / background job; define timeout and `UNAVAILABLE` semantics. |
| C15 | PII logging: services `print()` OCR output, QR URLs and official records (names, roll numbers). Frontend `Dashboard.jsx` `console.log`s the entire result. | `base_verification.py`, `Dashboard.jsx:~120` | Personal data in server logs and browser console. | Remove/redact before any real-data use. |

### Proposed target response (minimum)

```jsonc
{
  "result_id": "uuid",
  "doc_type": "SSLC|HSC",
  "data_origin": "live|simulated",          // see §4
  "verdict": "GENUINE|SUSPICIOUS|FAKE|UNVERIFIED|ERROR",
  "verdict_basis": "official_record|qr_only|image_only|none",
  "confidence": {"value": 0-100, "kind": "evidence_strength"},
  "official_verification": {"status": "COMPARED|UNAVAILABLE|NOT_CHECKED", "score": 0-100, "checks": {...}, "matched_year": null},
  "qr": {...},
  "fields": {"candidate_name": {"value": "", "source": "official|ocr"}, ...},
  "signals": {"layout_match": 0-1, "tamper_prob": 0-1, "cnn_tamper_prob": 0-1|null, "tabular_tamper_prob": 0-1|null},
  "explanation": ["..."],
  "error": null
}
```

Keep old keys for one release if the frontend ships separately.

## 3. State management

### Frontend (current)
- All state is local `useState`: `App` owns `results`/`loading`; `FileUploader` owns `docType`, `preview`, `fileName`, `validationError`, `isDragging`; `ReportDownloader` owns `downloading`/`error`.
- Issues to resolve before building on it:
  1. **No request cancellation / ordering.** Two quick uploads race; the slower response can overwrite the newer one. Use an `AbortController` or a request id.
  2. `setLoading` is a prop-drilled setter; loading, results and error are three separate pieces of state that can disagree (e.g. stale `results` while `loading`). Replace with one state machine: `idle → uploading → verifying → done | error`.
  3. Doc type is chosen *before* upload and captured at call time (correct), but changing the toggle afterward leaves the old result visible with no indication it was run as the other type. Show `doc_type` from the response (C7).
  4. Error and success results share the same `results` slot (ERROR is a fake result object built client-side). Model errors separately.
  5. Object-URL preview cleanup effect depends on `preview` but `processFile` also revokes manually, so the previous URL is revoked twice (harmless, but note).
  6. Input `accept` includes `image/webp`; backend decode via OpenCV/PDF path is untested for webp **(unverified)**.
- Recommendation: keep React state (no Redux needed); introduce a small `useVerification()` hook or `useReducer` holding `{phase, docType, file, result, error, requestId}`. No persistence of results (PII) — do not use localStorage.

### Backend
- Services are module-level singletons constructed at import (`routers/academic.py`) loading CNN/OCR/ML weights; import of `app.main` therefore requires models. Tests already accept this cost.
- `sys.path.insert(0, ml_engine)` twice, and `from explanation_engine import …` at import time: import-order fragile.
- Mutable `ocr_results` is modified inside `verify_official` (`roll_no` back-filled from official data) **before** comparison. A missing OCR roll number then trivially "matches" the official one. Treat as a verification-integrity bug, not state hygiene.
- No server-side result storage ⇒ `result_id` (§2 C5) needs either a signed token or a small store; decide which.
- `sslc_service_current_backup.py` and `backend/venv`, `backend.log`, `uvicorn-recovery*.log` sit in the tree; confirm they are not tracked/deployed.

## 4. Simulation-vs-real-data labeling rules

Context: the branch is `simulation-development`, but **no simulation mode exists in the code today**. "Simulated" currently appears only as: synthetic ML training data (`ml_engine/dataset*`, `augment.py`, `dataset_builder.py`), blank synthetic images in tests, and `templates/`. Separately, `backend/real_certs/` (7 real-looking student marksheet photos) and `dataset_backup_*` are **tracked in git** — these contain real personal data and should be confirmed/handled before any public push (privacy decision for the owner; not changed here).

Rules to adopt before implementing any simulation feature:

1. **Single source of truth:** every API response carries `data_origin: "live" | "simulated"`. Never infer from the verdict or from absent fields.
2. **Simulated results can never be GENUINE-stamped like live ones.** UI renders a persistent, non-dismissible "SIMULATED — not a real verification" banner, a different stamp style (dashed/grey border), and the PDF report carries a diagonal watermark plus the same line in the header and `/Subject` metadata.
3. **Provenance per signal**, not per page. Each of QR, official lookup, OCR fields, CNN, tabular model is tagged `live | simulated | skipped`. A result is `live` only if the **official lookup** was a real HTTP fetch of the board record. A real image with a *mocked* official lookup is `simulated`.
4. **Fail closed:** missing/unknown `data_origin` ⇒ treat as simulated in the UI and refuse to render a GENUINE stamp.
5. **Simulation must be opt-in and server-side**: env flag (e.g. `CERTIFYX_SIMULATION=1`) plus an explicit request marker; never a client-only toggle, never default-on in production config. Health endpoint reports the active mode. Production deploy (`render.yaml`/Dockerfile) must not set it.
6. **No mixed sourcing in one field:** a field is `official`, `ocr`, or `simulated`. Simulated values never fall through the `or` merge in `build_display_metadata` into a field labeled "Official record".
7. **Model-score honesty:** scores from models trained on synthetic data are labeled "model estimate (trained on synthetic tampering)" in UI and report. The ML block must not read as board verification. Note current copy ("AI-powered … against the issuing board") is accurate only for the official-lookup part.
8. **OCR-only results** keep the existing "OCR extracted" badge, plus verdict `UNVERIFIED` (see C1).
9. **Test data hygiene:** fixtures use synthetic/anonymised documents only; QR fixtures use a reserved fake domain, never the real board domain, so an accidental live call is detectable. Any test that touches the network is marked and skipped by default.
10. **Logs/exports** include `data_origin` so simulated runs cannot be mistaken for audit records.

## 5. End-to-end QA checkpoints (gate before / during implementation)

**Gate 0 — Baseline (before any change)**
- [ ] Record current test status: `cd backend && python -m unittest discover -s tests -v` (RECOVERY_REPORT says 5 pass on Python 3.8; re-confirm on target interpreter).
- [ ] `npm run build` in `frontend/` succeeds; note warnings.
- [ ] Confirm model files + both templates load (`/` reports `sslc_ml_available`).
- [ ] Confirm which handoff docs the team actually has (§0).

**Gate 1 — Contract**
- [ ] Pydantic models for request/response committed; OpenAPI schema reviewed; frontend types generated or hand-matched.
- [ ] Contract tests: success, UNVERIFIED, ERROR, 413, 400, 422 for both `sslc` and `hsc`, asserting HTTP status **and** envelope.
- [ ] `/api/report` accepts every response variant incl. ERROR and `official_verification: null` (regression for C4).
- [ ] `downloadReport` works with `VITE_API_BASE_URL` unset and set (C6).

**Gate 2 — Verdict policy (highest value)**
Table-driven tests over (QR state × official status × comparison score × ML available × cnn/ai scores) asserting:
- [ ] Official unavailable ⇒ never GENUINE (C1).
- [ ] No QR ⇒ at best `UNVERIFIED`, identical for SSLC and HSC (C2).
- [ ] QR authentic + official 100 ⇒ GENUINE regardless of noisy tamper score (existing override intent).
- [ ] Official score <80 with authentic QR ⇒ not GENUINE.
- [ ] OCR roll number missing must not auto-match (§3 back-fill).
- [ ] Confidence label never reads "% MATCH" for FAKE/SUSPICIOUS/UNVERIFIED.

**Gate 3 — Frontend states**
- [ ] Each verdict + ERROR + UNVERIFIED + loading + empty renders with correct stamp/message (component tests or screenshots).
- [ ] Rapid double-upload: final display equals the *last* file's result.
- [ ] 413, 5xx, offline, and timeout each show a distinct message.
- [ ] Doc-type toggle after a result: label reflects the type actually run.
- [ ] No `console.log` of results; no PII in browser storage.

**Gate 4 — Simulation labeling (§4)**
- [ ] With simulation off, no response carries `data_origin: simulated`; with it on, every response does, banner and watermark visible in UI **and** PDF.
- [ ] Missing `data_origin` renders as simulated (fail-closed).
- [ ] Production config (`render.yaml`, Dockerfile, Vercel env) verified free of the simulation flag.
- [ ] Simulated + official-lookup-mocked case cannot display the "Official record" badge.

**Gate 5 — Real-data E2E (manual, owner-approved documents only)**
- [ ] Genuine SSLC with QR (live lookup): GENUINE, 5/5 checks.
- [ ] Genuine HSC (check `matched_year` handling).
- [ ] Genuine photo, skewed / low light / PDF vs JPG: verdict stable.
- [ ] Altered marks with intact QR: official comparison flags `total_marks_match` false.
- [ ] Certificate with QR to a non-board domain: not GENUINE.
- [ ] No QR present: UNVERIFIED with OCR badge.
- [ ] Board site down / slow: `UNVERIFIED`, request returns within defined timeout, other requests not blocked (C14).
- [ ] Multi-page PDF: user is told only page 1 was checked.

**Gate 6 — Ops / security**
- [ ] CORS honours `ALLOWED_ORIGINS`; no `*` with credentials.
- [ ] Server logs contain no names/roll numbers at default log level.
- [ ] 20 MB limit enforced consistently on both routes.
- [ ] Concurrency smoke test: 3 simultaneous uploads complete; health stays responsive.
- [ ] Decision on `real_certs/` and `dataset_backup_*` tracked in git (remove from history/public repo or document consent).

## 6. Suggested implementation order

1. Verdict policy + contract models (C1, C2, C3, C8) — everything else depends on it.
2. Fix latent breakages (C4, C6, back-fill integrity).
3. Frontend state machine + request ordering (§3).
4. `data_origin` plumbing and UI/PDF labeling (§4).
5. Async/threadpool and logging/CORS hardening (C11, C14, C15).

## 7. Open questions for the owner

1. Where are the two analysis handoffs (§0)?
2. Should the PDF be server-attested (signed `result_id`) or explicitly client-supplied (C5)?
3. What should "simulation" mean concretely: mocked official lookup, synthetic uploads, or demo fixtures? §4 assumes the strictest reading.
4. Is HSC in scope for the demo (health says SSLC only; HSC has no ML verifier and a different verdict policy)?
5. Are the images in `backend/real_certs/` cleared for storage in the repo?
