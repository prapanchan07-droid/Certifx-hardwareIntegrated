# Backend analysis handoff

Branch inspected: `simulation-development`

This note describes the current FastAPI backend and a low-impact way to add virtual scanner and simulated imaging routes. The analysis was read-only; no application code was changed.

## Existing HTTP surface

| Method and path | Current behavior |
| --- | --- |
| `GET /` | Health response with service/version, supported document list (`SSLC`), and SSLC ML availability. |
| `POST /api/academic/sslc` | Accepts multipart upload field `file` and calls `SSLCVerificationService.verify`. |
| `POST /api/academic/hsc` | Accepts multipart upload field `file` and calls `HSCVerificationService.verify`. |
| `POST /api/report` | Accepts a JSON object, builds a PDF with `generate_pdf_report`, and streams it as `verification_report.pdf`. |

`main.py` currently includes only the academic router. `backend/app/routers/citizen.py`, `identity.py`, and `backend/app/schemas/verification.py` exist but are empty; they define no current routes or request/response models. Keep in mind that the health response advertises SSLC only even though the HSC route is registered.

## Verification pipeline

The academic router creates one SSLC service and one HSC service at module load and dispatches uploads to them. Both subclass `BaseVerificationService`, whose common flow is:

1. Read the upload; reject files over 20 MiB with HTTP 413. PDFs are rendered at 150 DPI using Poppler (`POPPLER_PATH` can configure its location), and only the first page is used. Other files are decoded as OpenCV images.
2. Deskew non-PDF images, then enhance the image. The enhancement step enlarges non-PDF input and sharpens it.
3. Scan QR candidates with `QREngine`; it tries several image variants and returns scan status, URL/data, domain, HTTPS status, and an authenticity flag.
4. Encode the processed image as PNG and run `OCREngine`. OCR uses multiple Tesseract passes and selects the best pass by anchor coverage, then dispatches to the HSC or SSLC parser based on recognized certificate text.
5. If the QR has data and an authentic domain, `OfficialVerifier` fetches the QR URL, extracts official record fields, and compares them to OCR output. If official data has a roll number and OCR missed it, the official value fills that OCR field. Official data is preferred when building display metadata.
6. Compare the image with the document template using `AIVerificationEngine`. If alignment/template analysis cannot run, it returns neutral `0.5` scores.
7. SSLC calculates a formula verdict/confidence, then attempts ML inference when `MLVerifier` is available. HSC has its own formula and also calls the optional ML layer. When an ML block exists, both services pass its signals to `DecisionEngine`, which can set the final decision and explanation fields.
8. Return the shared result shape from `build_response`: decision/confidence, AI and tamper scores, OCR metadata, display metadata, QR and official checks, and optional ML details. SSLC preserves `HTTPException`s (including invalid image and oversize upload) and converts other exceptions into an `ERROR` response. HSC currently catches all exceptions and returns an `ERROR` response.

The response has generic, document-level verification semantics; it does not represent scanner hardware state or imaging session state. QR domain authenticity is a separate flag from HTTPS security, and `DecisionEngine` considers both when it decides whether the QR is verified.

## Reusable services, engines, and data contracts

| Component | Reusable responsibility |
| --- | --- |
| `BaseVerificationService` | Upload loading/limits, preprocessing, QR/OCR calls, official-record flow, template analysis, optional ML invocation, shared success/error response construction. |
| `SSLCVerificationService`, `HSCVerificationService` | Document-specific orchestration, template selection, formula decisions, and optional decision-engine integration. SSLC configures `MLVerifier`; HSC currently inherits the base no-ML behavior unless configured separately. |
| `AIVerificationEngine` | Deskew/enhancement, ORB-based template alignment, structural similarity and recompression-based tamper indicators. |
| `OCREngine` | Image normalization, Tesseract passes, pass scoring, targeted name retry, document-type detection, and parser dispatch. |
| `QREngine` | QR detection across several image treatments and domain/HTTPS metadata extraction. |
| `OfficialVerifier` | Fetch/extract official web record fields and compare either single-year or HSC multi-year records. Comparison returns a score and per-field checks. |
| `DecisionEngine` | Combine QR, official comparison, image, CNN, and tabular-model signals into decision, confidence, risk, reason, explanation, and details. |
| `SSLCParser`, `HSCParser` | Certificate-specific extraction into dictionaries. HSC includes fields such as DOB, certificate type, group, medium, and session; SSLC returns the common name/roll/register/marks/institution fields. |
| `FuzzyMatcher`, parser/name utilities | Reusable normalization, fuzzy matching, and field validation helpers. |
| `generate_pdf_report` | Render the existing verification response fields into a PDF. |

There is no active Pydantic verification schema in `schemas/verification.py`; current request and response contracts are implicit in FastAPI handlers and returned dictionaries. For compatible integrations, treat the current response keys as the contract and add any simulation-specific fields in a wrapper object rather than renaming existing fields.

## Safe shape for virtual scanner and simulated imaging routes

Add a separate simulation router (for example, under `/api/simulation`) and include it from `main.py`. Keep the current academic router and `/api/academic/sslc`, `/api/academic/hsc`, `/api/report`, and `/` behavior unchanged. Distinct paths such as `/api/simulation/scanner` and `/api/simulation/imaging` keep the new behavior discoverable without overloading the existing verification routes.

- **Virtual scanner:** accept the same `file` upload and an optional document type, select the existing SSLC or HSC service, and invoke its normal verification flow. Return a simulation/session envelope containing scanner-specific state (for example, simulated device, capture metadata, or progress) alongside the unchanged verification response under a clearly named field such as `verification`. Do not interpret a scanner simulation result as official verification.
- **Simulated imaging:** use `load_document` and preprocessing/engine methods to model capture or imaging conditions, then return imaging metadata and/or the processed image artifact. If this route should also produce a verification decision, feed the simulated image through the existing service pipeline and return the normal response nested under the simulation result. Avoid copying OCR, QR, official comparison, or verdict logic into the route.
- **Shared service selection:** reuse the existing router service instances (or a single shared factory) rather than constructing a new set of expensive OCR/ML engines on every request. Select document type explicitly and reject unsupported values cleanly. Keep simulation-only fields separate from the service response.
- **Upload lifecycle:** `UploadFile.read()` consumes the stream. A route that needs both a simulation pass and a verification pass should read/retain the bytes once and supply fresh upload wrappers or refactor around a bytes/image helper in future application work. Do not pass an already-consumed upload to a second verification call.
- **Error compatibility:** preserve the existing 20 MiB upload limit and file decoding behavior. Do not change the existing endpoint exception handling to implement simulation behavior; map simulation-specific errors at the new route boundary while preserving the established verification payload.
- **Image handling:** keep transformations request-local (new image arrays); do not change template files or shared engine configuration. State clearly which simulated transforms were applied, and do not imply that a virtual scan or generated imaging result is a government or physical scanner validation.

This layout lets simulation endpoints compose the existing verification implementation while preserving existing consumers and keeping the current API response available intact.
