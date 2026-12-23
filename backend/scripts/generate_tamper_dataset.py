"""Synthetic tamper dataset (authentic vs locally edited) for ELA-CNN training.

    python scripts/generate_tamper_dataset.py --doc-type nptel \
        --input-dir C:\\Users\\vshar\\OneDrive\\Documents\\NPTEL_dataset \
        --out-dir C:\\Users\\vshar\\AIML\\tools\\tamper-training\\nptel

Design rules
* The input folder is read-only; the output folder must be outside the repo and
  the input folder.
* Documents are split into train/val FIRST (near-duplicate files share a group),
  then every sample derived from a document stays in that document's split. Edits
  that borrow a patch from another document only borrow from the same split.
* Both classes go through the same pipeline, so compression cannot give the label away:
      source -> capture augmentation -> [q1 JPEG pass, 70% of samples]
             -> [local edit: tampered only] -> final JPEG pass q2
  with q1, q2 drawn from the same 60..95 distribution for both classes.
* No flips or mirroring. Region masks of the edits are saved for diagnostics.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import sys
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

try:  # run as a script, or imported as scripts.generate_tamper_dataset in tests
    from generate_nptel_synthetic import REGIONS as NPTEL_REGIONS, group_duplicates, signature
except ImportError:  # pragma: no cover
    from scripts.generate_nptel_synthetic import REGIONS as NPTEL_REGIONS, group_duplicates, signature

IMAGE_EXT = (".jpg", ".jpeg", ".png")
EDITS = ("score_replace", "text_splice", "copy_move", "block_swap")
QUALITY_RANGE = (60, 95)
COMPRESSED_AUTHENTIC_MAX_Q = 75  # "compressed" authentic samples for the false-positive rate
DEFAULT_COUNTS = {"nptel": (6, 6), "hsc": (30, 30)}  # (authentic, tampered) per document


# -- helpers -----------------------------------------------------------------

def _inside(path: str, parent: str) -> bool:
    a, b = os.path.abspath(path), os.path.abspath(parent)
    try:
        return os.path.commonpath([a, b]) == b
    except ValueError:
        return False


def read_image(path: str, max_side: int) -> Optional[np.ndarray]:
    img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    if img is not None and max(img.shape[:2]) > max_side:
        s = max_side / float(max(img.shape[:2]))
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return img


def jpeg(img: np.ndarray, quality: int) -> Tuple[bytes, np.ndarray]:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    return buf.tobytes(), cv2.imdecode(buf, cv2.IMREAD_COLOR)


def assign_splits(group_ids: Sequence[str], val_ratio: float, seed: int) -> Dict[str, str]:
    groups = sorted(set(group_ids))
    random.Random(seed).shuffle(groups)
    n_val = min(len(groups) - 1, max(1, round(len(groups) * val_ratio))) if len(groups) > 1 else 0
    return {g: ("val" if k < n_val else "train") for k, g in enumerate(groups)}


# -- capture augmentation (applied to BOTH classes) --------------------------

def capture_augment(img: np.ndarray, rng: random.Random, max_side: int) -> np.ndarray:
    h, w = img.shape[:2]
    s = rng.uniform(0.75, 1.0)
    out = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    h, w = out.shape[:2]
    # rotation +-2 deg and a faint perspective (+-1.5% corner shifts)
    m = cv2.getRotationMatrix2D((w / 2, h / 2), rng.uniform(-2, 2), 1.0)
    out = cv2.warpAffine(out, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    jit = lambda d: rng.uniform(-0.015, 0.015) * d  # noqa: E731
    dst = np.float32([[jit(w), jit(h)], [w + jit(w), jit(h)], [w + jit(w), h + jit(h)], [jit(w), h + jit(h)]])
    out = cv2.warpPerspective(out, cv2.getPerspectiveTransform(src, dst), (w, h),
                              borderMode=cv2.BORDER_REPLICATE)
    if rng.random() < 0.4:
        out = cv2.GaussianBlur(out, (0, 0), rng.uniform(0.4, 1.2))
    if rng.random() < 0.4:
        noise = np.random.RandomState(rng.randrange(1 << 30)).normal(0, rng.uniform(1.0, 4.0), out.shape)
        out = np.clip(out.astype(np.float32) + noise, 0, 255).astype(np.uint8)
    return out


# -- finding where to edit -----------------------------------------------------

def ink_boxes(img: np.ndarray) -> List[Tuple[int, int, int, int]]:
    """Word/number-line shaped boxes around dark ink (names, marks, ids)."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    merged = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, cv2.getStructuringElement(
        cv2.MORPH_RECT, (max(9, w // 60), max(3, h // 250))))
    n, _, stats, _ = cv2.connectedComponentsWithStats(merged)
    boxes = []
    for x, y, bw, bh, area in stats[1:]:
        if 0.04 * w <= bw <= 0.45 * w and 0.010 * h <= bh <= 0.06 * h and area > 0.25 * bw * bh * 0.3:
            boxes.append((int(x), int(y), int(x + bw), int(y + bh)))
    return boxes


def block_box(img: np.ndarray, rng: random.Random) -> Tuple[int, int, int, int]:
    """A busy square-ish block (photo, QR code, seal): the best of 40 random windows by local contrast."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    side = int(rng.uniform(0.09, 0.18) * w)
    best, best_std = (0, 0, side, side), -1.0
    for _ in range(40):
        x, y = rng.randrange(0, max(1, w - side)), rng.randrange(0, max(1, h - side))
        std = float(gray[y:y + side, x:x + side].std())
        if std > best_std:
            best, best_std = (x, y, x + side, y + side), std
    return best


def _jitter_box(box, w, h, rng, shift=0.03, scale=(0.8, 1.25)):
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2.0 + rng.uniform(-shift, shift) * w, (y0 + y1) / 2.0 + rng.uniform(-shift, shift) * h
    bw, bh = (x1 - x0) * rng.uniform(*scale), (y1 - y0) * rng.uniform(*scale)
    nx0, ny0 = int(max(0, cx - bw / 2)), int(max(0, cy - bh / 2))
    nx1, ny1 = int(min(w, cx + bw / 2)), int(min(h, cy + bh / 2))
    if nx1 - nx0 < 8 or ny1 - ny0 < 6:
        return box
    return nx0, ny0, nx1, ny1


def region_box(img: np.ndarray, rng: random.Random, doc_type: str) -> Tuple[int, int, int, int]:
    """Layout-aware box: a detected ink line (jittered), or a jittered template field for NPTEL."""
    h, w = img.shape[:2]
    if doc_type == "nptel" and rng.random() < 0.35:
        x0, y0, x1, y1 = NPTEL_REGIONS[rng.choice(("name", "score", "roll"))]
        return _jitter_box((int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)), w, h, rng, 0.04, (0.7, 1.3))
    boxes = ink_boxes(img)
    if boxes:
        return _jitter_box(rng.choice(boxes), w, h, rng, 0.01, (0.85, 1.2))
    bw, bh = int(0.2 * w), int(0.03 * h)
    x, y = rng.randrange(0, w - bw), rng.randrange(0, h - bh)
    return x, y, x + bw, y + bh


def _fit(patch: np.ndarray, box) -> np.ndarray:
    x0, y0, x1, y1 = box
    return cv2.resize(patch, (max(1, x1 - x0), max(1, y1 - y0)), interpolation=cv2.INTER_AREA)


def paste(out: np.ndarray, patch: np.ndarray, box, rng: random.Random, feather: Optional[bool] = None) -> None:
    """Paste ``patch`` into ``out``; half the time with a feathered edge so a sharp rectangle isn't the tell."""
    x0, y0, x1, y1 = box
    if feather is None:
        feather = rng.random() < 0.5
    patch = _fit(patch, box)
    if not feather:
        out[y0:y1, x0:x1] = patch
        return
    pad = max(4, int(0.25 * min(x1 - x0, y1 - y0)))
    h, w = out.shape[:2]
    rx0, ry0, rx1, ry1 = max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad)
    roi = out[ry0:ry1, rx0:rx1].astype(np.float32)
    layer = roi.copy()
    layer[y0 - ry0:y1 - ry0, x0 - rx0:x1 - rx0] = patch
    m = np.zeros(roi.shape[:2], np.float32)
    m[y0 - ry0:y1 - ry0, x0 - rx0:x1 - rx0] = 1.0
    m = cv2.GaussianBlur(m, (0, 0), max(1.0, pad / 2.5))[:, :, None]
    out[ry0:ry1, rx0:rx1] = np.clip(roi * (1 - m) + layer * m, 0, 255).astype(np.uint8)


_FONTS = (cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_DUPLEX, cv2.FONT_HERSHEY_COMPLEX,
          cv2.FONT_HERSHEY_TRIPLEX, cv2.FONT_HERSHEY_PLAIN)


def digit_edit(out: np.ndarray, box, rng: random.Random) -> None:
    """Remove the ink in ``box`` (inpaint / median fill) and write new digits with a slightly different font."""
    x0, y0, x1, y1 = box
    roi = out[y0:y1, x0:x1]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    ink = (gray < np.percentile(gray, 35) - 10).astype(np.uint8) * 255 if gray.std() > 4 else np.zeros_like(gray)
    ink = cv2.dilate(ink, np.ones((3, 3), np.uint8), iterations=2)
    ink_px = roi[ink > 0]
    ink_colour = np.median(ink_px, axis=0) if len(ink_px) else np.array([40, 40, 40])
    if rng.random() < 0.6 and ink.any():
        roi[:] = cv2.inpaint(roi, ink, 3, cv2.INPAINT_TELEA)
    else:
        roi[:] = np.median(roi.reshape(-1, 3), axis=0).astype(np.uint8)
    text = "".join(rng.choice("0123456789") for _ in range(rng.choice((2, 2, 3, 4))))
    font = rng.choice(_FONTS)
    bh = y1 - y0
    scale = max(0.35, bh / (30.0 if font != cv2.FONT_HERSHEY_PLAIN else 22.0)) * rng.uniform(0.85, 1.05)
    thick = max(1, int(round(scale * rng.uniform(1.2, 1.9))))
    colour = tuple(int(np.clip(c + rng.uniform(-18, 18), 0, 255)) for c in ink_colour)
    x = x0 + max(2, int(0.05 * (x1 - x0)))
    base = y1 - max(2, bh // 4)
    for ch in text:  # per-character placement = uneven kerning
        (cw, _), _ = cv2.getTextSize(ch, font, scale, thick)
        if x + cw > x1:
            break
        cv2.putText(out, ch, (x, base + rng.randint(-1, 1)), font, scale, colour, thick, cv2.LINE_AA)
        x += cw + rng.randint(0, max(1, int(scale * 4)))
    soft = cv2.GaussianBlur(out[y0:y1, x0:x1], (0, 0), rng.uniform(0.3, 0.8))
    out[y0:y1, x0:x1] = soft


def apply_edit(img: np.ndarray, donor: np.ndarray, kind: str, rng: random.Random,
               doc_type: str) -> Tuple[np.ndarray, Tuple[int, int, int, int]]:
    out = img.copy()
    h, w = out.shape[:2]
    if kind == "block_swap":
        box = block_box(out, rng)
        dbox = block_box(donor, rng)
        paste(out, donor[dbox[1]:dbox[3], dbox[0]:dbox[2]], box, rng)
        return out, box
    box = region_box(out, rng, doc_type)
    x0, y0, x1, y1 = box
    if kind == "score_replace":
        digit_edit(out, box, rng)
    elif kind == "text_splice":
        donor_boxes = ink_boxes(donor)
        dbox = rng.choice(donor_boxes) if donor_boxes else region_box(donor, rng, doc_type)
        paste(out, donor[dbox[1]:dbox[3], dbox[0]:dbox[2]], box, rng)
    elif kind == "copy_move":
        boxes = [b for b in ink_boxes(img) if b != box] or [box]
        sbox = rng.choice(boxes)
        bw, bh = sbox[2] - sbox[0], sbox[3] - sbox[1]
        x = rng.randrange(0, max(1, w - bw))
        y = rng.randrange(0, max(1, h - bh))
        paste(out, img[sbox[1]:sbox[3], sbox[0]:sbox[2]], (x, y, x + bw, y + bh), rng)
        box = (x, y, x + bw, y + bh)
    else:
        raise ValueError(kind)
    return out, box


# -- dataset -----------------------------------------------------------------------

_QR_ID_RE = re.compile(r"(?:NOC|NPTEL)(\d{2}[A-Z]{2,4}\d{1,4}S\d{6,})", re.I)


def certificate_key(text: Optional[str]) -> Optional[str]:
    """Stable certificate identity from a QR payload / roll number (NOC and NPTEL spellings agree)."""
    m = _QR_ID_RE.search(text or "")
    return ("NPTEL" + m.group(1).upper())[:21] if m else None


def qr_certificate_key(img: np.ndarray) -> Optional[str]:
    """Certificate key from the page's QR: the app's multi-pass reader first, plain OpenCV as a fallback."""
    try:
        sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
        from app.core.qr_engine import QREngine
        key = certificate_key((QREngine().scan_and_verify(img) or {}).get("data"))
        if key:
            return key
    except Exception:  # noqa: BLE001 - never let QR trouble stop dataset generation
        pass
    det = cv2.QRCodeDetector()
    h, w = img.shape[:2]
    for crop in (img, img[h // 2:, :], img[h // 2:, w // 3:2 * w // 3]):
        try:
            data, _, _ = det.detectAndDecode(crop)
        except cv2.error:
            continue
        key = certificate_key(data)
        if key:
            return key
    return None


def merge_groups(group_of: Dict[str, str], key_of: Dict[str, Optional[str]]) -> Dict[str, str]:
    """Documents that share a certificate key end up in one group (union of the thumbnail groups)."""
    parent = {g: g for g in set(group_of.values())}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    first: Dict[str, str] = {}
    for doc, key in key_of.items():
        if key:
            if key in first:
                parent[find(group_of[doc])] = find(group_of[first[key]])
            else:
                first[key] = doc
    roots: Dict[str, List[str]] = {}
    for g in parent:
        roots.setdefault(find(g), []).append(g)
    label = {g: min(members) for members in roots.values() for g in members}
    return {doc: label[g] for doc, g in group_of.items()}


def check_no_leakage(rows: List[dict], key_of: Dict[str, Optional[str]]) -> None:
    """Raise if any group or certificate key appears in both train and val."""
    seen: Dict[str, str] = {}
    for r in rows:
        for ident in (("group", r["group_id"]), ("cert", key_of.get(r["doc_id"]))):
            if ident[1] is None:
                continue
            if seen.setdefault(ident[0] + ":" + ident[1], r["split"]) != r["split"]:
                raise RuntimeError("leak: %s %s is in both splits" % ident)


REALISTIC_OPS = ("field_swap", "badge_transplant", "subtle_overlay")


def recapture(img: np.ndarray, rng: random.Random) -> np.ndarray:
    """A print-and-photograph / screen re-capture: perspective, gamma, vignette, noise, softness."""
    h, w = img.shape[:2]
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    j = lambda d: rng.uniform(-0.035, 0.035) * d  # noqa: E731
    dst = np.float32([[j(w), j(h)], [w + j(w), j(h)], [w + j(w), h + j(h)], [j(w), h + j(h)]])
    out = cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (w, h), borderMode=cv2.BORDER_REPLICATE)
    gamma = rng.uniform(0.85, 1.2)
    out = (255.0 * (out.astype(np.float32) / 255.0) ** gamma)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
    out = out * (1.0 - rng.uniform(0.0, 0.18) * np.clip(r - 0.4, 0, 1))[:, :, None]
    out = out + np.random.RandomState(rng.randrange(1 << 30)).normal(0, rng.uniform(1.5, 5.0), out.shape)
    out = np.clip(out, 0, 255).astype(np.uint8)
    return cv2.GaussianBlur(out, (0, 0), rng.uniform(0.5, 1.3))


def _template_box(name: str, shape, rng: random.Random):
    h, w = shape[:2]
    x0, y0, x1, y1 = NPTEL_REGIONS[name]
    return _jitter_box((int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)), w, h, rng, 0.03, (0.8, 1.2))


def realistic_edit(base: np.ndarray, donor: np.ndarray, rng: random.Random,
                   doc_type: str) -> Tuple[np.ndarray, Tuple[int, int, int, int], str]:
    """A forger-style edit: another certificate's name/score/roll field, a badge or QR transplant,
    or a subtle digit change with almost the same ink and contrast."""
    out = base.copy()
    op = rng.choice(REALISTIC_OPS)
    if doc_type != "nptel":
        out, box = apply_edit(base, donor, rng.choice(EDITS), rng, doc_type)
        return out, box, "generic_edit"
    if op == "field_swap":
        box = _template_box(rng.choice(("name", "score", "roll")), out.shape, rng)
        paste(out, donor[box[1]:box[3], box[0]:box[2]], box, rng, feather=rng.random() < 0.6)
    elif op == "badge_transplant":
        box = _template_box("badge" if rng.random() < 0.7 else "qr", out.shape, rng)
        paste(out, donor[box[1]:box[3], box[0]:box[2]], box, rng, feather=rng.random() < 0.6)
    else:
        box = _template_box(rng.choice(("name", "score")), out.shape, rng)
        digit_edit(out, box, rng)
        x0, y0, x1, y1 = box
        out[y0:y1, x0:x1] = np.clip(out[y0:y1, x0:x1].astype(np.float32) * rng.uniform(0.96, 1.04), 0, 255).astype(np.uint8)
    return out, box, op


def hard_authentic(img: np.ndarray, rng: random.Random) -> Tuple[bytes, int, int]:
    """A genuine page that went through harsh sharing: resize, JPEG Q=60..85 twice, blur or sharpen."""
    h, w = img.shape[:2]
    s = rng.uniform(0.6, 1.0)
    out = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    if rng.random() < 0.3:  # same re-capture treatment the realistic edits get, so it is not a class tell
        out = recapture(out, rng)
    q1 = rng.randint(60, 85)
    out = jpeg(out, q1)[1]
    if rng.random() < 0.5:
        out = cv2.resize(out, (w, h), interpolation=cv2.INTER_CUBIC)
    if rng.random() < 0.5:
        out = cv2.GaussianBlur(out, (0, 0), rng.uniform(0.4, 1.1))
    else:
        soft = cv2.GaussianBlur(out, (0, 0), 1.0)
        out = cv2.addWeighted(out, 1.0 + rng.uniform(0.2, 0.6), soft, -rng.uniform(0.2, 0.6), 0)
    q2 = rng.randint(60, 85)
    return jpeg(out, q2)[0], q1, q2


def generate(doc_type: str, input_dir: str, out_dir: str, val_ratio: float = 0.2, seed: int = 42,
             authentic_per_doc: Optional[int] = None, tampered_per_doc: Optional[int] = None,
             max_side: int = 1600, hard: bool = False, hard_per_doc: int = 4,
             realistic: bool = False, realistic_per_doc: int = 4) -> dict:
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    if _inside(out_dir, repo) or _inside(out_dir, input_dir) or _inside(input_dir, out_dir):
        raise SystemExit("Refusing: the output folder must be outside the repository and the input folder.")
    if doc_type not in DEFAULT_COUNTS:
        raise SystemExit("--doc-type must be nptel or hsc")
    n_auth = authentic_per_doc if authentic_per_doc is not None else DEFAULT_COUNTS[doc_type][0]
    n_tamp = tampered_per_doc if tampered_per_doc is not None else DEFAULT_COUNTS[doc_type][1]

    docs: Dict[str, np.ndarray] = {}
    for f in sorted(os.listdir(input_dir)):
        if f.lower().endswith(IMAGE_EXT):
            img = read_image(os.path.join(input_dir, f), max_side)
            if img is not None:
                docs[os.path.splitext(f)[0]] = img
    if len(docs) < 2:
        raise SystemExit("Need at least 2 readable documents for a train/val split.")

    ids = sorted(docs)
    group_of = group_duplicates(ids, {i: signature(docs[i]) for i in ids})
    key_of: Dict[str, Optional[str]] = {i: None for i in ids}
    if doc_type == "nptel":  # certificate id from the QR when it can be read
        key_of = {i: qr_certificate_key(docs[i]) for i in ids}
        group_of = merge_groups(group_of, key_of)
    split_of_group = assign_splits(list(group_of.values()), val_ratio, seed)
    split_of = {i: split_of_group[group_of[i]] for i in ids}
    by_split = {s: [i for i in ids if split_of[i] == s] for s in ("train", "val")}

    rng = random.Random(seed)
    rows: List[dict] = []

    def emit(doc, label, final_bytes, kind, q1, q2, mode, mask=None, force_compressed=False,
             source_type=None):
        split = split_of[doc]
        name = "%s_%s_%04d.jpg" % (doc, "t" if label else "a", len(rows))
        rel = "%s/%s/%s" % (split, "tampered" if label else "authentic", name)
        path = os.path.join(out_dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(final_bytes)
        mask_rel = ""
        if mask is not None:
            mask_rel = "masks/%s/%s.png" % (split, name[:-4])
            os.makedirs(os.path.join(out_dir, os.path.dirname(mask_rel)), exist_ok=True)
            cv2.imencode(".png", mask)[1].tofile(os.path.join(out_dir, mask_rel))
        rows.append({"path": rel, "split": split, "label": label, "doc_id": doc, "group_id": group_of[doc],
                     "cert_group_id": group_of[doc], "cert_key": key_of.get(doc) or "",
                     "source_type": source_type or ("synthetic_edit" if label else "authentic"),
                     "kind": kind, "mode": mode, "q1": q1, "q2": q2,
                     "compressed_authentic": int(label == 0 and (force_compressed or q2 <= COMPRESSED_AUTHENTIC_MAX_Q)),
                     "mask": mask_rel})

    def sample(doc, label):
        base = capture_augment(docs[doc], rng, max_side)
        mode = "double" if rng.random() < 0.7 else "single"
        q1 = rng.randint(*QUALITY_RANGE) if mode == "double" else ""
        q2 = rng.randint(*QUALITY_RANGE)
        if mode == "double":
            base = jpeg(base, q1)[1]
        kind, mask = "authentic", None
        if label:
            peers = [d for d in by_split[split_of[doc]] if group_of[d] != group_of[doc]]
            donor = docs[rng.choice(peers)] if peers else base  # same split only
            if donor.shape != base.shape:
                donor = cv2.resize(donor, (base.shape[1], base.shape[0]))
            mask = np.zeros(base.shape[:2], np.uint8)
            kinds = []
            for _ in range(rng.choice((1, 1, 2))):
                kind_i = rng.choice(EDITS)
                base, box = apply_edit(base, donor, kind_i, rng, doc_type)
                mask[box[1]:box[3], box[0]:box[2]] = 255
                kinds.append(kind_i)
            kind = "+".join(kinds)
        emit(doc, label, jpeg(base, q2)[0], kind, q1, q2, mode, mask)

    for doc in ids:
        for _ in range(n_auth):
            sample(doc, 0)
        for _ in range(n_tamp):
            sample(doc, 1)
        if hard:
            for _ in range(hard_per_doc):
                data, q1, q2 = hard_authentic(capture_augment(docs[doc], rng, max_side), rng)
                emit(doc, 0, data, "hard_authentic", q1, q2, "double", None, force_compressed=True,
                     source_type="hard_authentic")
        if realistic:
            for _ in range(realistic_per_doc):
                peers = [d for d in by_split[split_of[doc]] if group_of[d] != group_of[doc]]
                if not peers:
                    continue
                base = capture_augment(docs[doc], rng, max_side)
                donor = docs[rng.choice(peers)]  # a non-peer certificate from the SAME split
                if donor.shape != base.shape:
                    donor = cv2.resize(donor, (base.shape[1], base.shape[0]))
                base, box, op = realistic_edit(base, donor, rng, doc_type)
                mask = np.zeros(base.shape[:2], np.uint8)
                mask[box[1]:box[3], box[0]:box[2]] = 255
                if rng.random() < 0.4:
                    base = recapture(base, rng)
                q1, q2 = rng.randint(*QUALITY_RANGE), rng.randint(*QUALITY_RANGE)
                if rng.random() < 0.7:
                    base = jpeg(base, q1)[1]
                emit(doc, 1, jpeg(base, q2)[0], op, q1, q2, "double", mask, source_type="realistic_edit")

    check_no_leakage(rows, key_of)

    with open(os.path.join(out_dir, "manifest.csv"), "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "doc_type": doc_type, "hard_authentic": hard, "realistic_edits": realistic,
        "by_source_type": {t: sum(r["source_type"] == t for r in rows)
                           for t in ("authentic", "hard_authentic", "synthetic_edit", "realistic_edit")}, "leakage_check": "ok",
        "qr_certificate_ids_read": sum(1 for v in key_of.values() if v),
        "documents": len(ids), "groups": len(set(group_of.values())), "seed": seed,
        "split_documents": {s: len(by_split[s]) for s in by_split},
        "samples": {s: {"authentic": sum(r["split"] == s and r["label"] == 0 for r in rows),
                        "tampered": sum(r["split"] == s and r["label"] == 1 for r in rows),
                        "compressed_authentic": sum(r["split"] == s and r["compressed_authentic"] for r in rows)}
                    for s in by_split},
    }
    with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump({"summary": summary, "group_split": split_of_group, "doc_group": group_of}, fh, indent=1)
    return summary


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--doc-type", required=True, choices=sorted(DEFAULT_COUNTS))
    p.add_argument("--input-dir", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--val-ratio", type=float, default=0.2)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--authentic-per-doc", type=int)
    p.add_argument("--tampered-per-doc", type=int)
    p.add_argument("--max-side", type=int, default=1600)
    p.add_argument("--hard-authentic", action="store_true",
                   help="add heavily re-compressed genuine samples (label 0, compressed_authentic=1)")
    p.add_argument("--hard-per-doc", type=int, default=4)
    p.add_argument("--realistic-edits", action="store_true",
                   help="add forger-style edits: cross-certificate field swaps, badge/QR transplants, subtle overlays, re-captures")
    p.add_argument("--realistic-per-doc", type=int, default=4)
    a = p.parse_args(argv)
    print(json.dumps(generate(a.doc_type, a.input_dir, a.out_dir, a.val_ratio, a.seed,
                              a.authentic_per_doc, a.tampered_per_doc, a.max_side,
                              a.hard_authentic, a.hard_per_doc, a.realistic_edits, a.realistic_per_doc), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
