# CertifyX Frontend Analysis & Handoff

## 1. Purpose & Scope

This document summarizes the current state of the CertifyX frontend (`frontend/`), its API integration with the FastAPI backend (`backend/`), and an architectural handoff for integrating:

1. A **Simulation Dashboard**
2. **Scanner Connect / Disconnect Controls**
3. **Three Simulated Imaging Steps**
4. An **Explainable Report View**

No existing application files were modified during this analysis.

---

## 2. Current Frontend Structure & Tooling

### 2.1 Tech Stack & Configuration

| Item | Details | Source |
| :--- | :--- | :--- |
| Framework | React `^18.3.1` + Vite `^5.4.2` | [package.json](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/package.json) |
| Styling | Tailwind CSS `^3.4.10`, PostCSS, Autoprefixer | [tailwind.config.js](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/tailwind.config.js) |
| Animation | Framer Motion `^11.3.19` + CSS keyframes (`stamp`, `hover`) | [package.json](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/package.json), [tailwind.config.js](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/tailwind.config.js) |
| Fonts | `Fraunces` (display), `Source Sans 3` (body), `IBM Plex Mono` (mono) | [index.html](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/index.html) |
| Dev Proxy | `/api` proxied to `http://localhost:8000` (`changeOrigin: true`) | [vite.config.js](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/vite.config.js) |
| Env Config | `VITE_API_BASE_URL="http://127.0.0.1:8000"` | [.env](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/.env) |
| Hosting | Vercel SPA rewrite (`/(.*) -> /index.html`), build output `dist/` | [vercel.json](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/vercel.json) |

### 2.2 Design Tokens (`tailwind.config.js` & `src/index.css`)

The UI uses an archival-ledger / official-record visual system:

- **Palette**: `paper` (`#F7F2E7`), `paper-line` (`#DCD2B8`), `ink` (`#1E2A44`), `ink-soft` (`#6B6354`), `seal` (`#8C3A2E`), `registrar` (`#2F6B4F`), `caution` (`#A87C2A`), `steel` (`#2E5677`).
- **Surface & Accessibility**: Subtle dotted paper background in [index.css](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/src/index.css), `#2E5677` `:focus-visible` outlines, and `prefers-reduced-motion` overrides.

### 2.3 Routes & Navigation

- **Client-side routing**: None is installed (`react-router-dom` is not in `package.json`).
- **Current entry flow**: [main.jsx](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/src/main.jsx) mounts [App.jsx](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/src/App.jsx) directly as a single-page two-column workbench (`lg:grid-cols-3`: 1-column left sidebar, 2-column right dashboard) with a header (`SealMark` + title) and disclaimer footer.
- [vercel.json](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/vercel.json) already configures a catch-all rewrite to `/index.html`, so adding multi-route navigation later will work on Vercel without hosting config changes.

---

## 3. Existing Workflows & Component Inventory

### 3.1 Top-Level State ([App.jsx](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/src/App.jsx))

`App.jsx` holds only two pieces of state:
- `results` (`null` initially, or the JSON payload returned by verification / synthetic network error)
- `loading` (boolean)

Layout rendering:
- **Left column (`lg:col-span-1`)**:
  - Always renders `<FileUploader setResults={setResults} setLoading={setLoading} />`
  - Conditionally renders `<VerificationMetrics results={results} />` when `results && results.final_decision !== "ERROR"`
- **Right column (`lg:col-span-2`)**:
  - Always renders `<Dashboard results={results} loading={loading} />`

### 3.2 Upload Workflow ([FileUploader.jsx](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/src/components/FileUploader.jsx))

1. **Certificate Type Selection**: Toggle between `10th SSLC` (`docType = "sslc"`) and `12th HSC` (`docType = "hsc"`). Note that changing `docType` does **not** re-submit a previously uploaded file; it applies to the next upload/drop.
2. **Client Validation**:
   - Allowed MIME types: `image/jpeg`, `image/png`, `image/webp`, `application/pdf`.
   - Max size: `20 MB` (`MAX_SIZE_MB = 20`).
   - Validation errors appear inline via `role="alert"`.
3. **Preview & Submission**:
   - Non-PDF files get a local blob preview via `URL.createObjectURL(file)` (revoked on replacement and unmount). PDFs show a filename chip with `PdfIcon`.
   - Selecting or dropping a valid file immediately clears `results`, sets `loading = true`, resets the `<input>` value (so the same file can be re-uploaded), and calls `verifyCertificate(file, currentDocType)`.
   - On response, it mutates `data.doc_type_used = currentDocType.toUpperCase()` and calls `setResults(data)`.
   - On thrown error, it populates `networkErrorResult()` with `final_decision: "ERROR"` and a generic connectivity error message.

### 3.3 Sidebar Metrics ([VerificationMetrics.jsx](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/src/components/VerificationMetrics.jsx))

Displays `ScanBar` progress meters (`0–100%`) for:
- **Layout match**: `ai_match_score`
- **Signs of tampering**: `tamper_probability`
- **CNN Tamper Prob** *(conditional)*: `ml_verification?.cnn_tamper_prob ?? decision_details?.cnn_probability`
- **Random Forest Model** *(conditional)*: `ml_verification?.rf_probability ?? decision_details?.rf_confidence`

### 3.4 Results View ([Dashboard.jsx](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/src/components/Dashboard.jsx))

`Dashboard` handles four mutually exclusive top-level states, then renders modular result cards:

1. **Loading (`loading === true`)**: `LoadingState` — animated dual-ring SVG seal + `"Checking against official records"`.
2. **Empty (`!results`)**: `EmptyState` — dashed card prompting the user to upload on the left.
3. **Error (`results.final_decision === "ERROR"`)**: Renders `VerdictStamp` (`UNREADABLE` / `FILE UNREADABLE`) and `extracted_metadata?.error`.
4. **Verification Result**:
   - **Verdict Band**: `VerdictStamp` (`GENUINE`, `SUSPICIOUS`, `FAKE`, `UNVERIFIED`, `ERROR` from [VerdictStamp.jsx](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/src/components/VerdictStamp.jsx)), `results.doc_type_used` badge, human-readable verdict headline (`VERDICT_MESSAGES`), `results.decision_reason`, `confidence_score%`, and `ml_verification?.explanation`.
   - **Decision Engine — Key Signals** *(conditional on `results.decision_explanation?.length > 0`)*: Bullet list of explanation strings generated by `DecisionEngine`.
   - **Checked against the issuing board**:
     - When `official_verification?.status === "MATCHED"`: Displays match count (`X of 5 match`) and pass/fail icons for `roll_no_match`, `reg_no_match`, `candidate_name_match`, `total_marks_match`, `institution_match`.
     - Otherwise: Displays context-specific fallback text for `"UNAVAILABLE"`, skipped check with QR present, or missing QR.
   - **Printed details (`DetailsCard` + [LedgerRow.jsx](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/src/components/LedgerRow.jsx))**:
     - Uses `display_metadata` (or falls back to `extracted_metadata` with `source: "ocr_extraction"`).
     - Badges either `Official record` (`registrar` green) or `OCR extracted` (`caution` amber).
     - Colors rows green/red using `official_verification.checks` only when `hasOfficialData` (`status === "MATCHED"`).
   - **QR Code Card**:
     - When `qr_verification?.status === "SCANNED"`: Displays `domain`, `is_secure`, `domain_authenticity`, and raw `qr_verification.data`.
     - Otherwise: Explains that OCR-only details cannot be cross-checked against the issuing board.
   - **AI model — top decision factors** *(conditional on `ml_verification?.top_factors?.length > 0`)*:
     - Shows up to 6 entries (`f.feature`, `f.value`, `f.importance`) with horizontal bars.
     - **Observed bug**: Bar width uses `Math.round(f.importance * 100 * 5)%` without `Math.min(100, ...)`, so any feature importance above `0.20` overflows the bar container.
   - **Report Action**: Renders `<ReportDownloader results={results} />`.

### 3.5 Report Actions ([ReportDownloader.jsx](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/src/components/ReportDownloader.jsx))

- Single button (`"Download verification report"` / `"Preparing report…"`).
- Calls `downloadReport(results)`, converts the returned `Blob` to an object URL, triggers download as `verification-report-${results?.extracted_metadata?.roll_no || "certificate"}.pdf`, and revokes the URL.
- Displays `"Couldn't generate the report. Try again in a moment."` on failure.

---

## 4. API Usage & Backend Contract Alignment

### 4.1 Frontend API Client ([src/lib/api.js](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/src/lib/api.js))

| Function | Method & Path | Request Payload | Response | Notes / Issues |
| :--- | :--- | :--- | :--- | :--- |
| `verifyCertificate(file, docType = "sslc")` | `POST ${API_BASE_URL}/api/academic/${docType.toLowerCase()}` | `FormData` with `file` | JSON (`VerificationResult`) | Uses `API_BASE_URL = import.meta.env.VITE_API_BASE_URL \|\| ""` |
| `downloadReport(results)` | `POST ${import.meta.env.VITE_API_BASE_URL}/api/report` | JSON (`results`) | `Blob` (`application/pdf`) | **Bug**: Reads `import.meta.env.VITE_API_BASE_URL` directly instead of `API_BASE_URL`; if env var is unset, URL becomes `"undefined/api/report"` instead of `"/api/report"`. |

### 4.2 Backend Endpoints & Payload Nuances

From `backend/app/main.py`, `backend/app/routers/academic.py`, `backend/app/services/`, and `backend/app/core/report_generator.py`:

- **Available academic routes**:
  - `POST /api/academic/sslc` (`SSLCVerificationService`)
  - `POST /api/academic/hsc` (`HSCVerificationService`)
  - `POST /api/report` (ReportLab PDF generator)
  - `GET /` (health check returning `status`, `service`, `document_supported`, `version`, `sslc_ml_available`)
- **SSLC vs. HSC payload difference**:
  - `SSLCVerificationService` instantiates `self.ml_verifier = MLVerifier()` and runs `DecisionEngine.evaluate()`, attaching `ml_verification`, `decision_reason`, `decision_explanation`, and `decision_details` when ML models are available.
  - `HSCVerificationService` does not currently instantiate `self.ml_verifier`, so `run_ml()` is a no-op and `ml_verification` / `decision_*` fields are omitted in HSC responses.
  - Note: `DecisionEngine.evaluate()` returns a `risk` field (`"LOW" | "MEDIUM" | "HIGH"`), but neither `sslc_service.py` nor `hsc_service.py` copies `decision["risk"]` onto the top-level response object yet.
- **PDF report coverage (`report_generator.py`)**:
  - Currently renders verdict, confidence, caveat, `extracted_metadata`, `official_verification`, `qr_verification`, `ai_match_score`, and `tamper_probability`.
  - It does **not** currently render `decision_reason`, `decision_explanation`, `decision_details`, `ml_verification.top_factors`, or simulation telemetry.
- **Missing backend endpoints for simulation**:
  - No routes currently exist in `backend/` for scanner connect/disconnect, hardware status, or stepwise multispectral/simulated imaging. Those must either be added to FastAPI or mocked/driven cleanly in a frontend simulation adapter layer.

---

## 5. Integration Plan for Upcoming Features

To preserve the existing working upload flow while adding the simulation workbench, scanner lifecycle controls, three imaging steps, and richer explainable reporting, organize the additions around a shared verification result contract and clear mode separation.

### 5.1 Navigation & Layout Integration

Recommended approach in [App.jsx](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/src/App.jsx):
- Add a clean segmented navigation bar in the `<header>` switching between two workspaces (either lightweight state/hash tabs or `react-router-dom` routes `/` and `/simulation`):
  1. **Standard Verification (`/`)**: Keeps the existing `FileUploader` + `VerificationMetrics` + `Dashboard` flow intact.
  2. **Scanner Simulation (`/simulation`)**: Hosts the Simulation Dashboard, Scanner Connect/Disconnect Controls, 3-Step Simulated Imaging Pipeline, and the Explainable Report View.
- Keep both modes emitting the **same canonical verification result schema** (plus an optional `simulation_trace` object) so `VerificationMetrics`, `ExplainableReport`, and `ReportDownloader` work seamlessly across both uploaded and simulated scans.

### 5.2 Scanner Connect / Disconnect Controls

Create a dedicated `ScannerControls` component styled with the existing `bg-white/60 border border-paper-line rounded-sm` card pattern and `IBM Plex Mono` status badges:

- **Connection state machine**: `disconnected` -> `connecting` -> `connected` -> `scanning` -> `error`.
- **Controls & UI elements**:
  - **Device / Profile Selector**: Select simulated scanner profile (e.g., `SSLC` / `HSC` platen profile or demo specimen preset) when disconnected.
  - **Status Pill**:
    - Disconnected: muted `ink-soft` indicator (`SCANNER OFFLINE`).
    - Connecting: `caution` amber pulse (`HANDSHAKING…`).
    - Connected: `registrar` green indicator (`SCANNER READY` + simulated DPI/calibration/channel readiness metadata).
    - Scanning: `steel` blue indicator (`CAPTURING STEP X/3`).
  - **Action Buttons**:
    - `Connect Scanner` (enabled when `disconnected` or `error`).
    - `Disconnect` (enabled when `connected`; disabled or protected with cancel-and-reset confirmation while `scanning`).
- **Behavior**:
  - Starting any imaging step is gated on `status === "connected"` (or `scanning` when advancing manually).
  - Disconnecting cleanly resets active step progress and clears transient frame buffers while optionally retaining the last completed report until a new session starts.

### 5.3 Three Simulated Imaging Steps

Replace the single opaque `LoadingState` during simulation runs with a structured **3-Step Imaging Pipeline** component (`ImagingPipelineSteps`) visible at the top of the Simulation Dashboard (and mirrored as compact status indicators in the sidebar):

| Step | Stage Name | What It Simulates / Executes | UI Outputs in Step Card |
| :--- | :--- | :--- | :--- |
| **Step 1** | **Optical RGB Capture & Alignment** | Platen acquisition, document edge detection, deskew angle correction, and template framing (`tn_10th_template.png` / `tn_hsc_template.png`). | Aligned specimen thumbnail, skew angle / resolution readout, `ai_match_score` preview, step status badge (`pending` / `running` / `done` / `error`). |
| **Step 2** | **Forensic / Multispectral Imaging Pass** | Simulated UV/IR or forensic enhancement pass: ELA (Error Level Analysis), Laplacian variance, splice/font anomaly detection, and `tamper_probability` / CNN heatmap estimation. | Interactive channel switcher (e.g., `RGB` / `Forensic ELA` / `UV-IR Overlay` preview or simulated inspection frame), anomaly region summary, intermediate `tamper_probability` and `cnn_tamper_prob`. |
| **Step 3** | **QR, OCR & Official Record Synthesis** | QR decoding (10-method scan), Tesseract OCR extraction, official board lookup & field comparison, Random Forest + `DecisionEngine` fusion. | QR domain/HTTPS badge, OCR extracted fields preview, official check match count, and handoff into the final `results` object. |

**Execution modes to support**:
- **Run Full Simulation** (auto-advances Steps 1 -> 2 -> 3 with realistic deterministic or backend-streamed stage timings).
- **Step-by-Step Mode** (`Run Step 1`, `Run Step 2`, `Run Step 3`) for interactive walkthroughs/demos, plus `Reset Scan`.
- **Real File + Simulation Hybrid**: Optionally allow attaching a file (or choosing a preset sample) before running Step 1 so Step 3 can call `POST /api/academic/{sslc|hsc}` for real backend OCR/QR/ML scoring while Steps 1–2 visualize the simulated scanner acquisition stages.

### 5.4 Explainable Report View

The current [Dashboard.jsx](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/src/components/Dashboard.jsx) already contains the building blocks of explainability (`VerdictStamp`, `decision_reason`, `decision_explanation`, `ml_verification.explanation`, `ml_verification.top_factors`, `official_verification.checks`, `DetailsCard`). Evolving this into a dedicated **Explainable Report View** (`ExplainableReport.jsx` or an upgraded `Dashboard.jsx`) should address four gaps:

1. **Consolidate Verdict, Override Notice & Risk Level**:
   - Display `final_decision`, `confidence_score`, `decision_reason`, and (when present) `ml_verification.override_applied` as an explicit callout explaining when a 100% official record match overrode noisy visual tamper signals.
   - Surface risk tier (`LOW` / `MEDIUM` / `HIGH`) derived either from a backend `decision_risk` field or mapped from `final_decision` when absent.
2. **Attach Imaging Step Evidence to the Report**:
   - Include a collapsible or tabbed **"Imaging & Forensic Evidence"** strip showing the Step 1 aligned scan, Step 2 forensic/tamper channel summary, and Step 3 QR/OCR extraction status alongside `VerificationMetrics`.
3. **Clarify Signal Attribution & Fix Factor Bar Scaling**:
   - Group `decision_explanation` ("Rule & Decision Engine Signals") and `ml_verification.explanation` ("Narrative Summary") in one unified **Explainable Decision Trace** section.
   - Display `decision_details` (`qr_verified`, `comparison_score`, `ai_score`, `tamper_score`, `cnn_probability`, `rf_confidence`) in a structured `LedgerRow`-style breakdown.
   - Clamp `ml_verification.top_factors` bar widths (`Math.min(100, Math.round(f.importance * 100 * 5))` or normalize against the max importance in `top_factors`) to prevent visual overflow.
4. **Side-by-Side Official vs. OCR Audit & Print/PDF Export**:
   - In `DetailsCard`, when `official_verification.status === "MATCHED"` and a field has `checks[checkKey] === false`, allow expanding or displaying both the `Official record` value and `OCR extracted` value for clear discrepancy inspection.
   - Keep `<ReportDownloader results={results} />` at the bottom (and optionally add a `Print / Save Explainable View` button using `@media print` CSS).
   - Coordinate with the backend (`report_generator.py`) if the downloaded PDF must also include `decision_reason`, `decision_explanation`, `ml_verification.top_factors`, and simulation step summaries.

---

## 6. Recommended Frontend Module Map

When implementing these features, the cleanest incremental structure inside `frontend/src/` is:

```text
src/
├── App.jsx                         # Header mode toggle (Upload Check / Simulation) + layout shell
├── lib/
│   ├── api.js                      # Fix downloadReport URL; add optional scanner/sim API helpers
│   └── simulationEngine.js         # Client-side state/mock adapter for scanner & 3-step pipeline
├── hooks/
│   └── useScannerSimulation.js     # Scanner connection state, 3-step runner, abort/reset logic
└── components/
    ├── FileUploader.jsx            # Existing upload workflow (unchanged behavior)
    ├── VerificationMetrics.jsx     # Existing sidebar meters (can also reflect live step metrics)
    ├── Dashboard.jsx               # Existing results view (or wrapper delegating to ExplainableReport)
    ├── ReportDownloader.jsx        # Existing PDF export action
    ├── ExplainableReport.jsx       # Unified explainable report view (signals, factors, imaging evidence)
    └── simulation/
        ├── SimulationDashboard.jsx # Main simulation workspace combining controls, steps & report
        ├── ScannerControls.jsx     # Connect / Disconnect controls, device profile, live status pill
        └── ImagingPipelineSteps.jsx# 3-step simulated imaging stepper + intermediate frame previews
```

### Immediate Pre-Implementation Checklist
- Fix `downloadReport` in [src/lib/api.js](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/src/lib/api.js) to use `API_BASE_URL` instead of `import.meta.env.VITE_API_BASE_URL`.
- Clamp factor bar widths in [src/components/Dashboard.jsx](file:///C:/Users/vshar/AIML/Hackathons/certifyx/frontend/src/components/Dashboard.jsx) (`line 335`).
- Decide whether scanner connection and the 3 simulated imaging steps will run purely via a frontend simulation state machine (`simulationEngine.js`) or call new backend endpoints under `/api/simulation/*`.
