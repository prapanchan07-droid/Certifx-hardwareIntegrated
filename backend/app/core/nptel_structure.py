"""Deterministic, compression-resistant layout checks for NPTEL certificate images.

No OCR and no learned model: the page is shrunk and blurred (which also hides JPEG blocking),
then bands where NPTEL certificates always carry content are tested for ink. Layouts differ
between cohorts, so every test is lenient and only the clearly broken cases are "critical".
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import cv2
import numpy as np

WORK_SIDE = 1000
# (name, top, bottom, left, right) as fractions of the page, and the minimum ink share.
BANDS = (
    ("header", 0.00, 0.18, 0.05, 0.95, 0.010),
    ("awardee", 0.20, 0.42, 0.20, 0.85, 0.008),
    ("score_table", 0.44, 0.78, 0.10, 0.90, 0.008),
)
FOOTER_TOP = 0.88
ROLL_TEXT_MIN = 0.025
CRITICAL = ("header_band_missing", "roll_footer_missing")


def _ink_mask(img_bgr: np.ndarray) -> np.ndarray:
    if max(img_bgr.shape[:2]) > WORK_SIDE:
        s = WORK_SIDE / float(max(img_bgr.shape[:2]))
        img_bgr = cv2.resize(img_bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    img = cv2.GaussianBlur(img_bgr, (0, 0), 1.2)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    sat = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)[:, :, 1].astype(np.float32)
    bg = float(np.median(gray))
    return (np.abs(gray - bg) > 45) | (sat > 90)


def _footer_edges(img_bgr: np.ndarray) -> Dict[str, float]:
    if max(img_bgr.shape[:2]) > WORK_SIDE:
        s = WORK_SIDE / float(max(img_bgr.shape[:2]))
        img_bgr = cv2.resize(img_bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    gray = cv2.GaussianBlur(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY), (0, 0), 1.2)
    e = cv2.Canny(gray, 40, 120) > 0
    h, w = e.shape
    strip = e[int(h * 0.93):, :]
    return {"left": float(strip[:, :int(w * 0.40)].mean()), "right": float(strip[:, int(w * 0.55):].mean())}


def _share(mask: np.ndarray, top: float, bottom: float, left: float, right: float) -> float:
    h, w = mask.shape
    part = mask[int(h * top):max(int(h * bottom), int(h * top) + 1), int(w * left):max(int(w * right), int(w * left) + 1)]
    return float(part.mean()) if part.size else 0.0


def structural_flags(img_bgr: Optional[np.ndarray], roll_readable: bool = True) -> List[Dict[str, Any]]:
    """List of {"code", "severity", "detail"}; empty when the page layout looks normal."""
    if img_bgr is None or img_bgr.ndim != 3 or min(img_bgr.shape[:2]) < 200:  # too small to assess
        return []
    mask = _ink_mask(img_bgr)
    flags: List[Dict[str, Any]] = []

    for name, top, bottom, left, right, minimum in BANDS:
        share = _share(mask, top, bottom, left, right)
        if share < minimum:
            code = "header_band_missing" if name == "header" else "%s_band_empty" % name
            flags.append({"code": code, "severity": "critical" if name == "header" else "warning",
                          "detail": "%s band has almost no content (%.1f%%)." % (name, share * 100)})

    # Roll-number text lives in the bottom strip, usually at the left, often on a solid bar. Edge density
    # sees the text but not the bar, so a wiped or moved roll number is caught even on a bar.
    # Cut-off 0.025: real certificates sit at ~0.07 (5th percentile 0.067); text wiped in place is < 0.021.
    edges = _footer_edges(img_bgr)
    if edges["left"] < ROLL_TEXT_MIN:
        if edges["right"] > 2 * ROLL_TEXT_MIN:
            flags.append({"code": "roll_footer_shifted", "severity": "warning",
                          "detail": "Footer text sits to the right; the roll number is normally at the left."})
        else:
            flags.append({"code": "roll_footer_missing",
                          "severity": "critical" if not roll_readable else "warning",
                          "detail": "The bottom strip where the roll number is printed has no text."})

    h, w = mask.shape
    footer = mask[int(h * FOOTER_TOP):, :]
    # A solid coloured/dark bar across the footer is typical, but not every cohort has one.
    rows = footer.mean(axis=1)
    if not (rows > 0.6).any():
        flags.append({"code": "footer_bar_not_found", "severity": "info",
                      "detail": "No solid footer bar spanning the page width."})
    return flags


def has_critical(flags: List[Dict[str, Any]]) -> bool:
    return any(f.get("severity") == "critical" for f in flags)
