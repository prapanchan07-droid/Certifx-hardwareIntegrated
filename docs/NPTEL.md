# NPTEL verification

## How a verdict is reached (no ML yet)
`POST /api/academic/nptel` (auth required, history saved as `doc_type = nptel`).

| Situation | Verdict |
|---|---|
| QR host is not `nptel.ac.in` or a subdomain (lookalikes rejected) | FAKE |
| QR link names a different roll number than the one printed | FAKE |
| Portal lookup finds the printed roll number, HTTPS QR, all checks pass | GENUINE |
| Authentic HTTPS QR, checks pass, portal not checked | UNVERIFIED (confidence 70) |
| Any printed-detail check fails, QR is plain HTTP, or no readable QR | SUSPICIOUS |
| Text does not look like an NPTEL certificate | SUSPICIOUS |

A missing QR is **not** FAKE: in the 110 genuine samples, OpenCV alone read the
QR on only 41 (the rest are small WhatsApp-style JPEGs). The YOLO locator and
the recovery passes are the way to improve that.

Checks (`nptel_verification.checks`): roll-number format, roll year = session
year, valid session (Jan-Apr / Jul-Oct/Dec style), score ranges, assignment +
exam = consolidated score (+-2), QR URL embeds the same roll number.

Layout match and tamper probability are returned as `null` ("not analysed"):
there is no NPTEL template or trained model.

Portal lookup is opt-in: `NPTEL_OFFICIAL_LOOKUP=yes` in `backend/.env`. It only
fetches a QR URL that already passed the nptel.ac.in HTTPS check, follows no
redirects, and counts a match only if the page contains the roll number. Its
page format was **not tested live**; anything else stays UNVERIFIED.

Supabase: existing projects must run `docs/supabase/migrations/001_add_nptel_doc_type.sql`,
otherwise NPTEL rows are rejected by the old CHECK constraint and not saved.

## Dataset generator
```
py -3.8 backend/scripts/generate_nptel_synthetic.py            # defaults below
  --input-dir  C:\Users\vshar\OneDrive\Documents\NPTEL_dataset   (read only)
  --output-dir %USERPROFILE%\AIML\data\nptel_synthetic            (outside the repo)
  --split 80,10,10 --seed 0 --genuine-aug 4 --tampered-per-cert 3 --max-side 1600
```
Writes `train|val|test/{genuine,tampered}/*.jpg`, `manifest.csv`, `splits.json`.

Guarantees: split by group (near-duplicate files merged by perceptual hash);
tamper donors come from the same split; no flips; every compression profile
(none, q90, q70, q50, WhatsApp-like) is drawn identically for both classes.
Tamper types: copy-move, text overlay, QR swap, badge swap. Field regions are
fixed fractions of the page, so they are approximate on shifted layouts.

## ML calibration plan (not implemented)
The SSLC CNN/RandomForest must not be reused: the CNN learned the SSLC layout
and the tabular model depends on an official-record comparison NPTEL lacks.
1. Train a small CNN on the generated train split; pick epochs on val.
2. Report on the **test** split, per compression profile and per tamper type:
   genuine false-positive rate and tamper recall. Compression must not predict
   the label (check by training a probe on compression alone).
3. Choose the threshold on val so genuine FPR <= 2% at *every* profile; fit
   isotonic/Platt calibration on val and report calibration error.
4. RandomForest inputs: CNN probability, QR status, the six checks. Use
   `class_weight` and calibration. Use ML only to downgrade UNVERIFIED/GENUINE
   to SUSPICIOUS, never to produce FAKE alone and never to upgrade.
5. Ship only if step 3 holds on a fresh set of real genuine and real forged
   certificates. Synthetic tampering is a proxy; 110 genuine samples are small.
   Until then the ML layer stays off.
