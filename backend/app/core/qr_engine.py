from __future__ import annotations

import cv2
import numpy as np
import tempfile
import os
from typing import Optional
from urllib.parse import urlparse

from app.core.qr_yolo import YoloQRDetector, configured_padding, crop_with_padding


class QREngine:

    ALLOWED_DOMAINS = [
        ".gov.in",
        "digilocker.gov.in",
        "verification.tn.gov.in",
        "certverify.tndge.org",
    ]

    def __init__(self, yolo_detector=None, allowed_domains=None):
        # Document types with a different issuer (e.g. NPTEL) pass their own list.
        self.allowed_domains = list(allowed_domains or self.ALLOWED_DOMAINS)
        # Optional YOLO locator (QR_YOLO_ONNX). Created lazily on first scan
        # so settings loaded at server startup are visible; None = OpenCV only.
        self._yolo = yolo_detector
        self._yolo_ready = yolo_detector is not None

    def _host_is_allowed(self, host: str) -> bool:
        return any(
            host == d.lstrip(".") or host.endswith("." + d.lstrip("."))
            for d in self.allowed_domains
        )

    def verify_domain(self, qr_data: str) -> dict:
        try:
            parsed = urlparse(qr_data)
            # hostname drops port and user@ and lowercases; a user@ part is
            # rejected outright because it is the usual way to fake a host.
            domain = parsed.hostname or ""
            is_secure = parsed.scheme == "https"
            is_authentic = (
                parsed.scheme in ("http", "https")
                and parsed.username is None
                and self._host_is_allowed(domain)
            )
            return {
                "status": "SCANNED",
                "is_secure": is_secure,
                "data": qr_data,
                "domain": domain,
                "domain_authenticity": is_authentic,
            }
        except Exception:
            return {
                "status": "SCANNED",
                "is_secure": False,
                "data": qr_data,
                "domain": None,
                "domain_authenticity": False,
            }

    def _try(self, detector, image) -> Optional[str]:
        try:
            qr_data, _, _ = detector.detectAndDecode(image)
            if qr_data and qr_data.strip():
                print("QR FOUND:", qr_data)
                return qr_data
        except Exception as e:
            print("QR decode error:", e)
        return None

    def _get_yolo(self):
        if not self._yolo_ready:
            self._yolo = YoloQRDetector.from_env()
            self._yolo_ready = True
        return self._yolo

    @staticmethod
    def _recovery_variants(gray: np.ndarray):
        """Deterministic, lazily built passes for small or compressed (e.g.
        WhatsApp) QR images: 2x then 3x INTER_CUBIC upscale, each as plain,
        unsharp-masked, CLAHE, Otsu and adaptive-threshold versions. Callers
        stop at the first decode, so easy images never reach the later passes."""
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        for scale in (2, 3):
            up = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
            yield up
            yield cv2.addWeighted(up, 1.6, cv2.GaussianBlur(up, (0, 0), 3), -0.6, 0)
            eq = clahe.apply(up)
            yield eq
            yield cv2.threshold(eq, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
            yield cv2.adaptiveThreshold(eq, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                        cv2.THRESH_BINARY, 31, 7)

    def _decode_recovery(self, detector, gray: np.ndarray) -> Optional[str]:
        for candidate in self._recovery_variants(gray):
            data = self._try(detector, candidate)
            if data:
                return data
        return None

    def _decode_crop(self, detector, crop: np.ndarray) -> Optional[str]:
        """Decode ladder for a crop around one QR: as-is, then recovery passes."""
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
        for candidate in (crop, gray):
            data = self._try(detector, candidate)
            if data:
                return data
        return self._decode_recovery(detector, gray)

    def _scan_with_yolo(self, img: np.ndarray):
        """(result or None, status) with status one of: disabled, no_boxes,
        boxes_not_decoded, error, decoded."""
        yolo = self._get_yolo()
        if yolo is None:
            return None, "disabled"
        try:
            boxes = yolo.detect(img)
            if not boxes:
                return None, "no_boxes"
            pad = configured_padding()
            detector = cv2.QRCodeDetector()
            for box in boxes:
                data = self._decode_crop(detector, crop_with_padding(img, box, pad))
                if data:
                    return self.verify_domain(data), "decoded:conf=%.2f" % box[4]
            return None, "boxes_not_decoded:%d" % len(boxes)
        except Exception as e:
            print("QR YOLO stage failed:", type(e).__name__)
            return None, "error"

    def scan_and_verify(self, img: np.ndarray) -> dict:
        """YOLO-located crops first (when configured), then the multi-pass
        OpenCV scan. Either way the payload goes through verify_domain.
        Logs one summary line per scan."""
        result, yolo_status = self._scan_with_yolo(img)
        if result is not None:
            result["detection_method"] = "yolo"
            print("QR SCAN: yolo=%s -> method=yolo" % yolo_status)
            return result
        result = self._scan_opencv(img)
        result["detection_method"] = "opencv" if result["status"] == "SCANNED" else None
        print("QR SCAN: yolo=%s -> method=%s%s" % (
            yolo_status, result["detection_method"] or "none",
            " (YOLO fell back to OpenCV)" if yolo_status != "disabled" else ""))
        return result

    def _scan_opencv(self, img: np.ndarray) -> dict:
        detector = cv2.QRCodeDetector()
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        # Method 1 — original colour
        d = self._try(detector, img)
        if d:
            return self.verify_domain(d)

        # Method 2 — grayscale
        d = self._try(detector, gray)
        if d:
            return self.verify_domain(d)

        # Method 3 — adaptive threshold
        thresh = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2
        )
        d = self._try(detector, thresh)
        if d:
            return self.verify_domain(d)

        # Method 4 — 3× enlarge
        d = self._try(detector, cv2.resize(gray, None, fx=3, fy=3,
                                           interpolation=cv2.INTER_CUBIC))
        if d:
            return self.verify_domain(d)

        # Method 5 — sharpen
        kernel = np.array([[-1, -1, -1], [-1, 9, -1], [-1, -1, -1]])
        d = self._try(detector, cv2.filter2D(gray, -1, kernel))
        if d:
            return self.verify_domain(d)

        # Method 6 — square-ish contour crops
        contours, _ = cv2.findContours(thresh, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in contours:
            x, y, w, h = cv2.boundingRect(cnt)
            if w * h < 5000:
                continue
            if not (0.7 < w / float(h) < 1.3):
                continue
            roi = gray[y:y + h, x:x + w]
            if roi.size == 0:
                continue
            roi = cv2.resize(roi, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
            d = self._try(detector, roi)
            if d:
                return self.verify_domain(d)

        # Method 7 — top-right region, detect then crop tight
        ih, iw = gray.shape
        top_right = gray[0:int(ih * 0.55), int(iw * 0.50):iw]
        retval, points = detector.detect(top_right)
        if retval and points is not None:
            pts = points[0].astype(int)
            x1, y1 = np.min(pts[:, 0]), np.min(pts[:, 1])
            x2, y2 = np.max(pts[:, 0]), np.max(pts[:, 1])
            crop = top_right[max(0, y1 - 20):y2 + 20, max(0, x1 - 20):x2 + 20]
            if crop.size > 0:
                crop = cv2.resize(crop, None, fx=8, fy=8, interpolation=cv2.INTER_CUBIC)
                d = self._try(detector, crop)
                if d:
                    return self.verify_domain(d)

        # Method 8 — multi-scale top-right
        for scale in (2, 3, 4):
            d = self._try(detector, cv2.resize(top_right, None, fx=scale, fy=scale,
                                               interpolation=cv2.INTER_CUBIC))
            if d:
                return self.verify_domain(d)

        # Method 9 — blur + upscale
        blur = cv2.GaussianBlur(gray, (5, 5), 0)
        for scale in (2, 3, 4):
            d = self._try(detector, cv2.resize(blur, None, fx=scale, fy=scale,
                                               interpolation=cv2.INTER_CUBIC))
            if d:
                return self.verify_domain(d)

        # Method 10 — full-page 4× upscale
        d = self._try(detector, cv2.resize(gray, None, fx=4, fy=4,
                                           interpolation=cv2.INTER_CUBIC))
        if d:
            return self.verify_domain(d)

        # Method 11 — low-res / compressed recovery on the certificate's QR
        # corner (only reached when everything above missed)
        corner = gray[0:int(ih * 0.45), int(iw * 0.55):iw]
        d = self._decode_recovery(detector, corner)
        if d:
            return self.verify_domain(d)

        print("QR NOT FOUND")
        return {
            "status": "NOT_FOUND",
            "is_secure": False,
            "data": None,
            "domain": None,
            "domain_authenticity": False,
        }