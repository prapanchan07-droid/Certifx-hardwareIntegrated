"""ELA-CNN tamper scoring through ONNX Runtime (CPU).

One model per document type, configured with NPTEL_TAMPER_ONNX / HSC_TAMPER_ONNX.
Everything here fails soft: an unset, missing or broken model gives ``None`` so callers
keep their existing heuristic path. ``ela_map`` is shared with the training script so
training and inference preprocess identically.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

import cv2
import numpy as np

logger = logging.getLogger(__name__)

DEFAULT_THRESHOLD = 0.74
ENV_KEYS = {"nptel": "NPTEL_TAMPER_ONNX", "hsc": "HSC_TAMPER_ONNX"}
ELA_QUALITY = 90
ELA_SCALE = 15.0
INPUT_SIZE = 224
MAX_SIDE = 1600  # same cap the training images were generated with


FEATURE_MODES = ("ela90", "mq", "hp")  # ela90 = original single-quality RGB ELA (default for old models)
_MQ_SCALES = {75: 10.0, 85: 16.0, 95: 30.0}  # higher quality -> smaller residual -> more gain


def _luma_ela(img: np.ndarray, quality: int, scale: float) -> np.ndarray:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("JPEG re-encode failed")
    again = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    y0 = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    y1 = cv2.cvtColor(again, cv2.COLOR_BGR2GRAY).astype(np.float32)
    return np.clip(np.abs(y0 - y1) * scale, 0, 255)


def _shrink(plane: np.ndarray, size: int) -> np.ndarray:
    """Local max before shrinking so small edits are not averaged away."""
    k = max(1, int(max(plane.shape[:2]) / float(size)))
    if k > 1:
        plane = cv2.dilate(plane, np.ones((k, k), np.uint8))
    return np.clip(cv2.resize(plane, (size, size), interpolation=cv2.INTER_AREA), 0, 255)


def ela_map(img_bgr: np.ndarray, size: int = INPUT_SIZE, mode: str = "ela90") -> np.ndarray:
    """Tamper features as float32 CHW in [0, 1], shape (3, size, size).

    ela90: RGB error level at Q=90.  mq: luma residuals at Q=75/85/95 (keeps signal on images
    that were already compressed).  hp: luma ELA Q=90, luma ELA Q=75 and a Laplacian high-pass.
    """
    img = img_bgr
    if max(img.shape[:2]) > MAX_SIDE:
        s = MAX_SIDE / float(max(img.shape[:2]))
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    if mode == "ela90":
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, ELA_QUALITY])
        if not ok:
            raise ValueError("JPEG re-encode failed")
        again = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        diff = np.clip(np.abs(img.astype(np.float32) - again.astype(np.float32)) * ELA_SCALE, 0, 255)
        diff = _shrink(diff, size)
        return (diff[:, :, ::-1].transpose(2, 0, 1) / 255.0).astype(np.float32)
    if mode == "mq":
        planes = [_luma_ela(img, q, sc) for q, sc in sorted(_MQ_SCALES.items())]
    elif mode == "hp":
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        lap = np.clip(np.abs(cv2.Laplacian(cv2.GaussianBlur(gray, (0, 0), 0.8), cv2.CV_32F)) * 6.0, 0, 255)
        planes = [_luma_ela(img, 90, ELA_SCALE), _luma_ela(img, 75, _MQ_SCALES[75]), lap]
    else:
        raise ValueError("unknown feature mode %r" % mode)
    return (np.stack([_shrink(p, size) for p in planes]) / 255.0).astype(np.float32)


class TamperScorer:
    def __init__(self, session, doc_type: str, input_name: Optional[str] = None,
                 mode: str = "ela90", size: int = INPUT_SIZE, threshold: float = DEFAULT_THRESHOLD):
        self.session = session
        self.threshold = threshold
        self.doc_type = doc_type
        self.mode = mode
        self.size = size
        self.input_name = input_name or session.get_inputs()[0].name

    @classmethod
    def from_path(cls, path: str, doc_type: str) -> Optional["TamperScorer"]:
        if not path or not os.path.isfile(path):
            if path:
                logger.warning("Tamper ONNX model for %s not found; using heuristic path", doc_type)
            return None
        try:
            import onnxruntime as ort
            session = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
            threshold = DEFAULT_THRESHOLD
            mode, size = "ela90", INPUT_SIZE  # models without a sidecar are the original 224px ELA
            side = os.path.splitext(path)[0] + ".json"
            if os.path.isfile(side):
                import json
                with open(side, encoding="utf-8") as fh:
                    meta = json.load(fh)
                mode = meta.get("features", mode)
                size = int(meta.get("input_size", size))
                threshold = float(meta.get("threshold", threshold))
                if not 0.0 < threshold < 1.0:
                    threshold = DEFAULT_THRESHOLD
                if mode not in FEATURE_MODES:
                    raise ValueError("unknown feature mode")
            return cls(session, doc_type, mode=mode, size=size, threshold=threshold)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Tamper ONNX model for %s could not load (%s)", doc_type, type(exc).__name__)
            return None

    @classmethod
    def from_env(cls, doc_type: str) -> Optional["TamperScorer"]:
        key = ENV_KEYS.get((doc_type or "").lower())
        if not key:
            return None
        return cls.from_path((os.getenv(key) or "").strip(), doc_type.lower())

    def score(self, img_bgr: np.ndarray) -> Optional[float]:
        """Tamper probability in [0, 1], or None if inference fails."""
        try:
            x = ela_map(img_bgr, self.size, self.mode)[None]
            logit = float(np.asarray(self.session.run(None, {self.input_name: x})[0]).reshape(-1)[0])
            return float(1.0 / (1.0 + np.exp(-logit)))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Tamper ONNX inference failed (%s)", type(exc).__name__)
            return None
