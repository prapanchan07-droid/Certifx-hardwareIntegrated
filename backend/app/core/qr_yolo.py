"""Optional YOLO QR *locator* (ONNX Runtime). It only finds where a QR code is;
decoding and domain checks stay in QREngine, so it cannot invent a QR result.

Enable with QR_YOLO_ONNX=<path to a YOLOv8/YOLO11 detection .onnx export>.
Unset, missing, or unloadable -> disabled, and QREngine uses OpenCV only.
Needs `onnxruntime` (see requirements-yolo.txt); it is imported lazily.
"""

from __future__ import annotations

import ast
import json
import os
from typing import Iterable, List, Optional, Set, Tuple

import cv2
import numpy as np

Box = Tuple[int, int, int, int, float]  # x1, y1, x2, y2, confidence

_LETTERBOX_GRAY = 114
_MIN_QR_ASPECT = 0.35


def _env_float(name: str, default: float, low: float, high: float) -> float:
    try:
        value = float(os.environ.get(name, ""))
    except ValueError:
        return default
    return value if low <= value <= high else default


def _parse_qr_class_ids(session) -> Optional[Set[int]]:
    """Identify QR class indices from ONNX metadata when multi-class labels exist."""
    raw_env = os.environ.get("QR_YOLO_CLASS_IDS", "").strip()
    if raw_env:
        try:
            ids = {int(part.strip()) for part in raw_env.split(",") if part.strip()}
            if ids:
                return ids
        except ValueError:
            pass
    try:
        meta = session.get_modelmeta().custom_metadata_map or {}
        raw_names = meta.get("names")
        if not raw_names:
            return None
        try:
            names = json.loads(raw_names)
        except Exception:
            names = ast.literal_eval(raw_names)
        if not isinstance(names, dict) or len(names) <= 1:
            return None
        qr_ids = {
            int(k)
            for k, v in names.items()
            if "qr" in str(v).lower()
        }
        return qr_ids or None
    except Exception:
        return None


class YoloQRDetector:
    def __init__(self, session, conf: float = 0.25, iou: float = 0.45,
                 imgsz: int = 640, max_det: int = 5,
                 qr_class_ids: Optional[Iterable[int]] = None):
        self.session = session
        self.conf = conf
        self.iou = iou
        self.max_det = max_det
        self.imgsz = imgsz
        self.qr_class_ids: Optional[Set[int]] = (
            {int(c) for c in qr_class_ids} if qr_class_ids is not None
            else _parse_qr_class_ids(session)
        )
        shape = session.get_inputs()[0].shape  # [1, 3, H, W]; dynamic -> str/None
        if len(shape) == 4 and isinstance(shape[2], int) and isinstance(shape[3], int):
            self.imgsz = max(shape[2], shape[3])
        self.input_name = session.get_inputs()[0].name

    @classmethod
    def from_env(cls) -> Optional["YoloQRDetector"]:
        path = os.environ.get("QR_YOLO_ONNX", "").strip()
        if not path:
            return None
        if not os.path.isfile(path):
            print("QR YOLO disabled: QR_YOLO_ONNX does not point to a file")
            return None
        try:
            import onnxruntime as ort

            session = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
            return cls(
                session,
                conf=_env_float("QR_YOLO_CONF", 0.25, 0.01, 0.99),
            )
        except Exception as e:  # missing onnxruntime, bad model...
            print("QR YOLO disabled:", type(e).__name__)
            return None

    # -- inference ------------------------------------------------------

    def _letterbox(self, img: np.ndarray):
        h, w = img.shape[:2]
        scale = min(self.imgsz / h, self.imgsz / w)
        nh, nw = max(1, round(h * scale)), max(1, round(w * scale))
        resized = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
        canvas = np.full((self.imgsz, self.imgsz, 3), _LETTERBOX_GRAY, np.uint8)
        top, left = (self.imgsz - nh) // 2, (self.imgsz - nw) // 2
        canvas[top:top + nh, left:left + nw] = resized
        return canvas, scale, left, top

    def detect(self, img: np.ndarray) -> List[Box]:
        """QR boxes in `img` pixel coordinates, best first. [] on any failure."""
        try:
            canvas, scale, left, top = self._letterbox(img)
            blob = canvas[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
            output = self.session.run(None, {self.input_name: np.ascontiguousarray(blob)})[0]
            return self.decode_output(output, scale, left, top, img.shape[1], img.shape[0])
        except Exception as e:
            print("QR YOLO detect failed:", type(e).__name__)
            return []

    def decode_output(self, output: np.ndarray, scale: float, left: int, top: int,
                      width: int, height: int) -> List[Box]:
        """Turns a YOLOv8/11 output (1, 4+classes, N) or (1, N, 4+classes) into
        boxes. YOLOv5-style outputs with an objectness column are not supported."""
        pred = np.asarray(output)[0]
        if pred.shape[0] < pred.shape[1]:
            pred = pred.T  # -> (N, 4 + classes)
        if pred.shape[1] < 5:
            return []
        class_scores = pred[:, 4:]
        best_classes = class_scores.argmax(axis=1)
        scores = class_scores.max(axis=1)
        keep = scores >= self.conf
        if self.qr_class_ids is not None and class_scores.shape[1] > 1:
            keep = keep & np.isin(best_classes, sorted(self.qr_class_ids))
        pred, scores = pred[keep], scores[keep]
        if len(scores) == 0:
            return []

        cx, cy, bw, bh = pred[:, 0], pred[:, 1], pred[:, 2], pred[:, 3]
        x1 = (cx - bw / 2 - left) / scale
        y1 = (cy - bh / 2 - top) / scale
        x2 = (cx + bw / 2 - left) / scale
        y2 = (cy + bh / 2 - top) / scale
        rects = [[float(a), float(b), float(c - a), float(d - b)]
                 for a, b, c, d in zip(x1, y1, x2, y2)]
        indices = cv2.dnn.NMSBoxes(rects, scores.astype(float).tolist(), self.conf, self.iou)

        boxes: List[Box] = []
        for i in np.array(indices).reshape(-1):
            bx1, by1 = max(0, int(x1[i])), max(0, int(y1[i]))
            bx2, by2 = min(width, int(np.ceil(x2[i]))), min(height, int(np.ceil(y2[i])))
            bw_px, bh_px = bx2 - bx1, by2 - by1
            if bw_px >= 8 and bh_px >= 8 and min(bw_px, bh_px) / float(max(bw_px, bh_px)) >= _MIN_QR_ASPECT:
                boxes.append((bx1, by1, bx2, by2, float(scores[i])))
        boxes.sort(key=lambda b: b[4], reverse=True)
        return boxes[: self.max_det]


def crop_with_padding(img: np.ndarray, box: Box, pad: float) -> np.ndarray:
    """Crop `box` grown by `pad` (fraction of its longer side) plus a white
    border, so the QR keeps the quiet zone decoders need."""
    x1, y1, x2, y2, _ = box
    margin = int(max(x2 - x1, y2 - y1) * pad)
    h, w = img.shape[:2]
    crop = img[max(0, y1 - margin):min(h, y2 + margin),
               max(0, x1 - margin):min(w, x2 + margin)]
    if crop.size == 0:
        return crop
    return cv2.copyMakeBorder(crop, 16, 16, 16, 16, cv2.BORDER_CONSTANT,
                              value=(255, 255, 255))


def configured_padding() -> float:
    return _env_float("QR_YOLO_PAD", 0.15, 0.0, 1.0)
