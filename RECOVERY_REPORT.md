# CertifyX Recovery Report

**Recovery branch:** `codex/recovery-20261215`  
**Base:** `28a94bd` (`main` was one commit ahead of `origin/main` at `d92bf37`)  
**Status:** Recovery and offline validation completed; see remaining environment limits below.

## Repository safety and history

- Created the recovery branch without resetting, cleaning, or discarding the working tree.
- Preserved the pre-existing `backend/app/services/sslc_service_current_backup.py`, `backend/venv/`, `backend.log`, and other untracked files.
- The original tree already had a manual SSLC edit. It matched the `d92bf37` decision-engine path, but that path indexed `ml_block` unconditionally. `BaseVerificationService.run_ml()` returns `None` when the models are unavailable or inference fails, so the unconditional path breaks verification in that case. SSLC now runs the decision engine when an ML result exists, keeps the formula fallback otherwise, and returns the decision explanation fields when available.
- The stated “latest commit removed the decision engine” finding is only partly borne out by the checked-in `28a94bd` version: it still invokes the engine when `ml_block` exists and guards the unavailable-model case. The safe conditional behavior was retained.
- The latest commit also changed `ai_engine.py`, added/updated the synthetic data builder and CNN training/evaluation assets, and changed frontend components and API handling. These changes were preserved. Earlier OCR and deskew history remains in the branch ancestry; those files were not reverted.

## Changes made

- Fixed `/` health reporting in `backend/app/main.py`. It previously tried to read `sslc_service` as an attribute of FastAPI’s `APIRouter`; it now imports the service instance directly.
- Added API and SSLC decision fallback regression coverage under `backend/tests/`.
- Updated the optional ML additions to the CPU PyTorch/torchvision versions verified in the available Python 3.8 environment. Removed duplicate and conflicting scikit-learn, pandas, and joblib pins from that additions file; the main requirements already pin those libraries.
- Changed the CNN evaluation example to use `labels_merged.csv`, which has one header and one row per tracked training image.
- Did not replace or retrain model files, move dataset files, or change certificate templates.

### Files changed or added

- `backend/app/main.py` — health-route service reference.
- `backend/app/services/sslc_service.py` — safe ML decision fallback and response details; retained the preserved backup file.
- `backend/ml_engine/certifyx_ml_addon/requirements_additions.txt` — tested CPU CNN runtime pins without overriding the tabular model's scikit-learn version.
- `backend/ml_engine/eval_by_tamper_type.py` — corrected evaluation example to use the clean merged labels file.
- `backend/tests/test_app.py` and `backend/tests/test_sslc_service.py` — API and fallback regression tests.
- `RECOVERY_REPORT.md` — this report and local run instructions.

### Newer changes preserved

- `backend/app/core/ai_engine.py` deskew/image-analysis changes from `d92bf37`.
- `backend/ml_engine/dataset_builder.py`, `train_cnn.py`, `eval_by_tamper_type.py`, and the newer synthetic dataset/label artifacts from `28a94bd`.
- The current CNN checkpoint and tabular model, after loading and inference checks.
- Frontend upload, result, report, HSC/SSLC API selection, and local API-base fallback changes in `frontend/src/`.

## Model, data, and template integrity

- Current CNN checkpoint: **6,211,970 bytes**, SHA-256 `5bd2e38cfda153dcb9d3cadeced4d231cd11289da6aafda9c5b1f493d498f2da`.
- `origin/main` checkpoint: **6,211,970 bytes**, SHA-256 `173d6139c112cbfb27e7ac73a411a6a9216ddfd3db47520db66f0c396e990292`.
- The checkpoints differ in weights, but both have the same 449 MobileNet state-dict key names and 244 tensor storage entries. The current checkpoint loaded successfully with the current inference architecture and produced a finite score on an in-memory blank image. No authenticity conclusion was drawn from that synthetic input.
- The tabular artifact loaded and predicted under scikit-learn **1.3.2**, the version pinned in `backend/requirements.txt`. A separate Python 3.11 environment had scikit-learn 1.4.0 and failed prediction with a missing `monotonic_cst` attribute. Keep the artifact and scikit-learn version aligned; scikit-learn documents cross-version joblib loading as unsupported ([model persistence guidance](https://scikit-learn.org/stable/model_persistence.html)).
- `backend/ml_engine/dataset/genuine/` and `tampered/` each contain 300 images. `labels_merged.csv` has 600 data rows matching those files. The previous augmented genuine/tampered images remain in `backend/dataset_backup_genuine_old/` (182 files) and `backend/dataset_backup_tampered_old/` (175 files); Git identified their moves as byte-identical renames.
- `labels.csv` contains a second header at line 302, so it has one extra non-data row. It was left intact; use `labels_merged.csv` for evaluation.
- SSLC points to `tn_10th_template.png`; HSC points to `tn_hsc_template.png`. Both files exist and decode as images (1240×1755 and 1836×2698 respectively).

## Dependency compatibility

- The deployment Dockerfile uses Python 3.11. The available working local interpreter is Python 3.8; its installed packages differ from the project pins: NumPy 1.24.3, OpenCV 4.13.0, FastAPI 0.124.4, Uvicorn 0.33.0, scikit-learn 1.3.2, PyTorch 2.4.1 CPU, and torchvision 0.19.1. The requested requirements set itself was not installed in this run.
- `backend/requirements.txt` pins NumPy 1.24.4 with `opencv-python-headless` 4.9.0.80. Those pins were not changed. The much larger `requirements-lock.txt`/`local_sorted.txt` snapshots mix differing package versions and include both OpenCV contrib and headless distributions; do not use those snapshots to install this backend.
- The clean project-local `backend/venv/` contains only pip/setuptools/wheel. A fresh temporary Python 3.11 venv could not reach the configured package index because DNS/network access was unavailable, so package installation was not verified there.
- CNN inference packages are optional in the base requirements and the verifier intentionally falls back when they are absent. The additions file now pins the tested CPU PyTorch pair. The official PyTorch installation page lists this same CPU pair for Linux and Windows ([PyTorch 2.4.1 installation commands](https://docs.pytorch.org/get-started/previous-versions/)).

## Validation results

- `py -3.8 -m unittest discover -s tests -v` — **5 tests passed**. Covers the health route, both academic upload routes using a blank synthetic image, PDF report generation, and SSLC decision behavior with and without ML output.
- `py -3.8 -m py_compile app/services/sslc_service.py tests/test_sslc_service.py` — passed. The changed API and evaluation files were also checked by import/test execution and syntax review.
- `npm run build` — passed. Vite emitted only the existing stale Browserslist database notice.
- Synthetic QR generation/decoding through OpenCV — passed; the synthetic TN verification-domain URL decoded and was recognized as HTTPS.
- CNN and tabular inference on an in-memory synthetic feature vector — passed under Python 3.8 with the current model files.
- Offline `OfficialVerifier.compare_records()` synthetic fixture — returned a full field match. This tests local comparison code only; no government verification site was contacted.
- API health, SSLC/HSC route execution, and PDF report generation were exercised in-process with FastAPI `TestClient`. A separate Uvicorn process initialized, but cross-process requests to local ports timed out in this execution environment; port 8000 was also already occupied. Frontend build and endpoint/proxy wiring were checked, but a browser-to-backend request was not confirmed.
- The existing browser tab at `http://localhost:5173/` displayed a multispectral simulation workbench whose title/content do not match this repository's `frontend/index.html`. A direct attempt to open the Vite network address was refused. I left that existing tab untouched and do not count it as this repository's running frontend.

## Remaining issues and run instructions

- Tesseract OCR is not installed/on `PATH` in the tested host. The synthetic API requests completed, but OCR returned no text. Install Tesseract with English and Tamil language data before relying on OCR extraction.
- Official government lookups were not tested. Only offline field comparison was exercised, so no claim is made that the issuing-board website is currently reachable or returns valid records.
- For local development, install `backend/requirements.txt` into a virtual environment, then install `backend/ml_engine/certifyx_ml_addon/requirements_additions.txt` if CNN inference is needed. Install Tesseract separately. From `backend/`, run `python -m uvicorn app.main:app --reload --port 8000`. From `frontend/`, run `npm install` once and `npm run dev`; Vite proxies `/api` to `http://localhost:8000`.
- The current frontend `frontend/.env` points to `http://127.0.0.1:8000`; its production build passed. Open the project frontend from a browser on the same host after both local servers are reachable; that browser end-to-end step remains unverified here.
