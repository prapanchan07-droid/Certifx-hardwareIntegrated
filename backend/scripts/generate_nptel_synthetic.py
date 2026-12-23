"""Build a grouped train/val/test dataset of genuine and tampered NPTEL
certificates from a folder of genuine ones (read-only input).

    py -3.8 scripts/generate_nptel_synthetic.py [--input-dir DIR] [--output-dir DIR]

Guarantees
- The input folder is only read. The output folder must be outside the repo
  and outside the input folder (the script refuses otherwise).
- Split is by certificate GROUP, never by image: every original, genuine
  augmentation and tampered sample made from a certificate lands in that
  certificate's split. Near-duplicate files (same certificate saved twice) are
  merged into one group by a thumbnail pixel comparison, so twins cannot straddle splits.
- Tampered samples only borrow patches from certificates in the SAME split.
- No flips or mirroring anywhere (they would produce impossible layouts).
- Every compression profile is applied to BOTH classes with the same
  probabilities, so JPEG quality alone cannot separate genuine from tampered.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
from typing import Dict, List, Sequence, Tuple

import cv2
import numpy as np

DEFAULT_INPUT = r"C:\Users\vshar\OneDrive\Documents\NPTEL_dataset"
DEFAULT_OUTPUT = os.path.join(os.path.expanduser("~"), "AIML", "data", "nptel_synthetic")
IMAGE_EXT = (".jpg", ".jpeg", ".png")
SPLITS = ("train", "val", "test")

# Field regions as (x0, y0, x1, y1) fractions of the page; generous because the
# layout shifts a little between certificates.
REGIONS = {
    "name": (0.28, 0.24, 0.74, 0.34),
    "score": (0.28, 0.44, 0.74, 0.52),
    "roll": (0.02, 0.93, 0.32, 0.99),
    "qr": (0.49, 0.89, 0.58, 1.00),
    "badge": (0.03, 0.24, 0.16, 0.44),
}
TAMPER_TYPES = ("copy_move", "text_overlay", "qr_swap", "badge_swap")
# (name, jpeg quality or None, long-side cap or None, recompress passes)
COMPRESSION = (("none", None, None, 0), ("q90", 90, None, 1), ("q70", 70, None, 1),
               ("q50", 50, None, 1), ("whatsapp", 55, 1280, 2))


# -- grouping and splitting ------------------------------------------------

def signature(img: np.ndarray) -> np.ndarray:
    """Small blurred grayscale thumbnail. Certificates share one template, so
    a coarse perceptual hash cannot tell two different people apart (it merged
    110 real certificates into 14 groups); a pixel comparison can."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    return cv2.GaussianBlur(cv2.resize(g, (128, 96), interpolation=cv2.INTER_AREA), (3, 3), 0).astype(np.float32)


# Different people on the same course differ by >= ~0.45 mean grey levels on
# the real dataset; an exact re-save differs by ~0.
DUPLICATE_MAD = 0.25


def group_duplicates(ids: Sequence[str], sigs: Dict[str, np.ndarray],
                     max_mad: float = DUPLICATE_MAD) -> Dict[str, str]:
    """cert_id -> group_id; files whose thumbnails differ by <= max_mad share a group."""
    parent = {i: i for i in ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    ordered = list(ids)
    for a in range(len(ordered)):
        for b in range(a + 1, len(ordered)):
            if float(np.abs(sigs[ordered[a]] - sigs[ordered[b]]).mean()) <= max_mad:
                parent[find(ordered[b])] = find(ordered[a])
    groups: Dict[str, List[str]] = {}
    for i in ordered:
        groups.setdefault(find(i), []).append(i)
    return {i: min(members) for members in groups.values() for i in members}


def assign_splits(group_ids: Sequence[str], ratios: Tuple[float, float, float] = (0.8, 0.1, 0.1),
                  seed: int = 0) -> Dict[str, str]:
    """group_id -> split. Deterministic; with >=3 groups every split gets one."""
    groups = sorted(set(group_ids))
    random.Random(seed).shuffle(groups)
    n = len(groups)
    n_val = max(1, round(n * ratios[1])) if n >= 3 else 0
    n_test = max(1, round(n * ratios[2])) if n >= 3 else 0
    out = {}
    for k, g in enumerate(groups):
        out[g] = "val" if k < n_val else "test" if k < n_val + n_test else "train"
    return out


# -- augmentation ----------------------------------------------------------

def _rotate(img, angle):
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255))


def _lighting(img, rng):
    h, w = img.shape[:2]
    lo = rng.uniform(0.82, 0.95)
    ramp = np.linspace(lo, 1.0, w if rng.random() < 0.5 else h, dtype=np.float32)
    grad = np.tile(ramp, (h, 1)) if len(ramp) == w else np.tile(ramp[:, None], (1, w))
    if rng.random() < 0.5:
        grad = grad[:, ::-1] if len(ramp) == w else grad[::-1, :]  # gradient direction only
    return np.clip(img.astype(np.float32) * grad[:, :, None], 0, 255).astype(np.uint8)


def augment_genuine(img: np.ndarray, rng: random.Random) -> Tuple[np.ndarray, str]:
    """Mild deskew (2-5 deg), optional blur and lighting gradient. Never flips."""
    angle = rng.uniform(2, 5) * rng.choice((-1, 1))
    out = _rotate(img, angle)
    tags = ["rot%+.1f" % angle]
    if rng.random() < 0.5:
        sigma = rng.uniform(0.4, 1.2)
        out = cv2.GaussianBlur(out, (0, 0), sigma)
        tags.append("blur%.1f" % sigma)
    if rng.random() < 0.5:
        out = _lighting(out, rng)
        tags.append("light")
    return out, "+".join(tags)


def compress(img: np.ndarray, profile: str) -> np.ndarray:
    for name, quality, cap, passes in COMPRESSION:
        if name != profile:
            continue
        out = img
        if cap and max(out.shape[:2]) > cap:
            s = cap / float(max(out.shape[:2]))
            out = cv2.resize(out, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        for _ in range(passes):
            ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, quality])
            out = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        return out
    raise ValueError("unknown compression profile " + profile)


# -- tampering ------------------------------------------------------------

def _box(img, region):
    h, w = img.shape[:2]
    x0, y0, x1, y1 = region
    return int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)


def _paste(dst, src, region):
    x0, y0, x1, y1 = _box(dst, region)
    patch = src[int(region[1] * src.shape[0]):int(region[3] * src.shape[0]),
                int(region[0] * src.shape[1]):int(region[2] * src.shape[1])]
    if patch.size == 0:
        return
    dst[y0:y1, x0:x1] = cv2.resize(patch, (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA)


def tamper(img: np.ndarray, donor: np.ndarray, kind: str, rng: random.Random) -> np.ndarray:
    out = img.copy()
    if kind == "copy_move":
        field = rng.choice(("name", "score", "roll"))
        _paste(out, donor, REGIONS[field])
    elif kind == "text_overlay":
        field = rng.choice(("name", "score", "roll"))
        x0, y0, x1, y1 = _box(out, REGIONS[field])
        bg = tuple(int(v) for v in np.median(out[y0:y1, x0:x1].reshape(-1, 3), axis=0))
        cv2.rectangle(out, (x0, y0), (x1, y1), bg, -1)
        text = {"name": "RAHUL KUMAR", "score": "92", "roll": "NPTEL25CS999S123456789"}[field]
        fg = (255, 255, 255) if field == "roll" else (20, 20, 20)
        scale = max(0.4, (y1 - y0) / 80.0)
        cv2.putText(out, text, (x0 + 8, y1 - (y1 - y0) // 4), cv2.FONT_HERSHEY_SIMPLEX, scale,
                    fg, max(1, int(scale * 2)), cv2.LINE_AA)
    elif kind == "qr_swap":
        _paste(out, donor, REGIONS["qr"])
    elif kind == "badge_swap":
        _paste(out, donor, REGIONS["badge"])
    else:
        raise ValueError(kind)
    return out


# -- pipeline --------------------------------------------------------------

def _inside(path: str, parent: str) -> bool:
    a, b = os.path.abspath(path), os.path.abspath(parent)
    try:
        return os.path.commonpath([a, b]) == b
    except ValueError:
        return False


def _read(path: str, max_side: int):
    img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    if img is not None and max(img.shape[:2]) > max_side:
        s = max_side / float(max(img.shape[:2]))
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return img


def _write(path: str, img: np.ndarray) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    buf.tofile(path)


def generate(input_dir: str, output_dir: str, ratios=(0.8, 0.1, 0.1), seed: int = 0,
             genuine_aug: int = 4, tampered_per_cert: int = 3, max_side: int = 1600) -> dict:
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    if _inside(output_dir, repo) or _inside(output_dir, input_dir) or _inside(input_dir, output_dir):
        raise SystemExit("Refusing: the output folder must be outside the repository and the input folder.")

    files = sorted(f for f in os.listdir(input_dir) if f.lower().endswith(IMAGE_EXT))
    images = {}
    for f in files:
        img = _read(os.path.join(input_dir, f), max_side)
        if img is not None:
            images[os.path.splitext(f)[0]] = (f, img)
    if len(images) < 3:
        raise SystemExit("Need at least 3 readable certificates to make three splits.")

    ids = sorted(images)
    group_of = group_duplicates(ids, {i: signature(images[i][1]) for i in ids})
    split_of_group = assign_splits(list(group_of.values()), ratios, seed)
    split_of = {i: split_of_group[group_of[i]] for i in ids}
    by_split = {s: [i for i in ids if split_of[i] == s] for s in SPLITS}

    rng = random.Random(seed)
    profiles = [c[0] for c in COMPRESSION]
    rows: List[dict] = []

    def emit(cert, img, label, aug, tamper_type="", donor=""):
        profile = rng.choice(profiles)  # same draw for both classes
        out = compress(img, profile)
        split = split_of[cert]
        name = "%s_%s_%03d.jpg" % (cert, label[:1] + (tamper_type[:2] if tamper_type else "g"), len(rows))
        rel = os.path.join(split, label, name)
        _write(os.path.join(output_dir, rel), out)
        rows.append({"path": rel.replace("\\", "/"), "split": split, "label": label, "cert_id": cert,
                     "group_id": group_of[cert], "source_file": images[cert][0], "aug": aug,
                     "tamper_type": tamper_type, "compression": profile, "donor_cert_id": donor})

    for n_cert, cert in enumerate(ids):
        base = images[cert][1]
        emit(cert, base, "genuine", "original")
        for _ in range(genuine_aug):
            aug_img, tag = augment_genuine(base, rng)
            emit(cert, aug_img, "genuine", tag)
        peers = [c for c in by_split[split_of[cert]] if group_of[c] != group_of[cert]]
        for k in range(tampered_per_cert):
            kind = TAMPER_TYPES[(n_cert + k) % len(TAMPER_TYPES)]  # offset so every type appears at any --tampered-per-cert
            donor = rng.choice(peers) if peers else cert  # same split only
            donor_img = images[donor][1]
            if donor_img.shape != base.shape:
                donor_img = cv2.resize(donor_img, (base.shape[1], base.shape[0]))
            src = augment_genuine(base, rng)[0] if rng.random() < 0.5 else base
            emit(cert, tamper(src, donor_img, kind, rng), "tampered", "tamper", kind, donor)

    os.makedirs(output_dir, exist_ok=True)
    with open(os.path.join(output_dir, "manifest.csv"), "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "certificates": len(ids), "groups": len(set(group_of.values())), "samples": len(rows),
        "per_split_groups": {s: len({group_of[c] for c in by_split[s]}) for s in SPLITS},
        "per_split_samples": {s: sum(r["split"] == s for r in rows) for s in SPLITS},
        "seed": seed,
    }
    with open(os.path.join(output_dir, "splits.json"), "w", encoding="utf-8") as fh:
        json.dump({"summary": summary, "group_split": split_of_group, "cert_group": group_of}, fh, indent=1)
    return summary


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--input-dir", default=DEFAULT_INPUT)
    p.add_argument("--output-dir", default=DEFAULT_OUTPUT)
    p.add_argument("--split", default="80,10,10", help="train,val,test percentages")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--genuine-aug", type=int, default=4)
    p.add_argument("--tampered-per-cert", type=int, default=3)
    p.add_argument("--max-side", type=int, default=1600)
    a = p.parse_args(argv)
    parts = [float(x) for x in a.split.split(",")]
    if len(parts) != 3 or abs(sum(parts) - 100) > 1e-6:
        p.error("--split needs three numbers summing to 100")
    print(json.dumps(generate(a.input_dir, a.output_dir, tuple(x / 100 for x in parts), a.seed,
                              a.genuine_aug, a.tampered_per_cert, a.max_side), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
