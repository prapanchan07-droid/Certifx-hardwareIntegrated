"""QR domain checks and the optional YOLO locator stage (no weights needed)."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

from app.core.qr_engine import QREngine
from app.core.qr_yolo import YoloQRDetector

URL = "https://verification.tn.gov.in/result?id=42"


def qr_page(url=URL, size=240, at=(560, 90), page=(800, 1000)):
    """White page with one real, decodable QR; returns (page, (x1, y1, x2, y2))."""
    small = cv2.QRCodeEncoder.create().encode(url)
    qr = cv2.resize(small, (size, size), interpolation=cv2.INTER_NEAREST)
    img = np.full((page[1], page[0], 3), 255, np.uint8)
    x, y = at
    img[y:y + size, x:x + size] = cv2.cvtColor(qr, cv2.COLOR_GRAY2BGR)
    return img, (x, y, x + size, y + size)


def fake_session(box, page, imgsz=640, conf=0.9, extra=None):
    """A stand-in onnxruntime session that 'detects' `box` (page pixels)."""
    scale = min(imgsz / page[1], imgsz / page[0])
    left = (imgsz - round(page[0] * scale)) // 2
    top = (imgsz - round(page[1] * scale)) // 2
    x1, y1, x2, y2 = box
    rows = [[((x1 + x2) / 2) * scale + left, ((y1 + y2) / 2) * scale + top,
             (x2 - x1) * scale, (y2 - y1) * scale, conf]]
    rows += extra or []
    rows += [[0.0, 0.0, 0.0, 0.0, 0.0]] * 40  # real outputs have thousands of rows
    output = np.array(rows, np.float32).T[None]  # (1, 5, N) like YOLOv8
    return SimpleNamespace(
        get_inputs=lambda: [SimpleNamespace(name="images", shape=[1, 3, imgsz, imgsz])],
        run=lambda names, feeds: [output],
    )


class DomainCheckTests(unittest.TestCase):
    def check(self, url):
        return QREngine().verify_domain(url)

    def test_real_board_hosts_pass_over_https(self):
        for url in ("https://verification.tn.gov.in/x",
                    "https://results.digilocker.gov.in:8443/x",
                    "HTTPS://VERIFICATION.TN.GOV.IN/x",
                    "https://certverify.tndge.org/x"):
            with self.subTest(url=url):
                result = self.check(url)
                self.assertTrue(result["domain_authenticity"])
                self.assertTrue(result["is_secure"])

    def test_lookalike_hosts_are_rejected(self):
        for url in ("https://evil.gov.in.attacker.example/x",
                    "https://good.gov.in@attacker.example/x",
                    "https://attacker.example/?u=.gov.in",
                    "https://evilcertverify.tndge.org/x",
                    "javascript://verification.tn.gov.in/%0Aalert(1)",
                    "verification.tn.gov.in/x",
                    "not a url"):
            with self.subTest(url=url):
                self.assertFalse(self.check(url)["domain_authenticity"])

    def test_http_is_authentic_but_not_secure(self):
        result = self.check("http://verification.tn.gov.in/x")
        self.assertTrue(result["domain_authenticity"])
        self.assertFalse(result["is_secure"])


class YoloStageTests(unittest.TestCase):
    def setUp(self):
        self.page, self.box = qr_page()

    def engine(self, session=None):
        detector = YoloQRDetector(session) if session else None
        return QREngine(yolo_detector=detector)

    def test_disabled_without_weights_and_opencv_still_decodes(self):
        with patch.dict(os.environ):
            os.environ.pop("QR_YOLO_ONNX", None)
            result = QREngine().scan_and_verify(self.page)
        self.assertEqual(result["data"], URL)
        self.assertEqual(result["detection_method"], "opencv")
        self.assertTrue(result["domain_authenticity"])

    def test_missing_or_unloadable_model_disables_the_stage(self):
        for value in ("", "C:/no/such/model.onnx"):
            with self.subTest(value=value), patch.dict(os.environ, {"QR_YOLO_ONNX": value}):
                self.assertIsNone(YoloQRDetector.from_env())

    def test_yolo_crop_is_decoded_and_verified_without_the_full_scan(self):
        engine = self.engine(fake_session(self.box, (800, 1000)))
        with patch.object(engine, "_scan_opencv") as full_scan:
            result = engine.scan_and_verify(self.page)
        full_scan.assert_not_called()
        self.assertEqual(result["detection_method"], "yolo")
        self.assertEqual(result["data"], URL)
        self.assertTrue(result["domain_authenticity"])

    def test_yolo_result_still_goes_through_domain_verification(self):
        page, box = qr_page("https://evil.gov.in.attacker.example/x")
        result = self.engine(fake_session(box, (800, 1000))).scan_and_verify(page)
        self.assertEqual(result["detection_method"], "yolo")
        self.assertFalse(result["domain_authenticity"])

    def test_wrong_box_falls_back_to_opencv(self):
        engine = self.engine(fake_session((10, 700, 120, 810), (800, 1000)))
        result = engine.scan_and_verify(self.page)
        self.assertEqual(result["detection_method"], "opencv")
        self.assertEqual(result["data"], URL)

    def test_failing_detector_falls_back_to_opencv(self):
        session = fake_session(self.box, (800, 1000))
        session.run = Mock(side_effect=RuntimeError("model exploded"))
        result = self.engine(session).scan_and_verify(self.page)
        self.assertEqual(result["detection_method"], "opencv")

    def test_no_qr_anywhere_is_not_found(self):
        blank = np.full((800, 600, 3), 255, np.uint8)
        result = self.engine(fake_session((100, 100, 200, 200), (600, 800))).scan_and_verify(blank)
        self.assertEqual(result["status"], "NOT_FOUND")
        self.assertIsNone(result["detection_method"])

    def test_output_decoding_applies_threshold_nms_and_scaling(self):
        detector = YoloQRDetector(fake_session(self.box, (800, 1000)))
        scale = 640 / 1000
        left = (640 - round(800 * scale)) // 2
        rows = [
            [300.0, 300.0, 100.0, 100.0, 0.90],   # kept
            [302.0, 301.0, 100.0, 100.0, 0.60],   # overlaps -> suppressed by NMS
            [100.0, 100.0, 50.0, 50.0, 0.05],     # below the confidence threshold
        ] + [[0.0, 0.0, 0.0, 0.0, 0.0]] * 40
        output = np.array(rows, np.float32).T[None]
        boxes = detector.decode_output(output, scale, left, 0, 800, 1000)
        self.assertEqual(len(boxes), 1)
        x1, y1, x2, y2, conf = boxes[0]
        self.assertAlmostEqual(conf, 0.90, places=2)
        self.assertAlmostEqual(x1, (250 - left) / scale, delta=2)
        self.assertAlmostEqual(y2, 350 / scale, delta=2)


if __name__ == "__main__":
    unittest.main()


def degrade(page, factor=0.35, quality=30):
    """Shrink and JPEG-compress a page like a forwarded WhatsApp photo."""
    small = cv2.GaussianBlur(
        cv2.resize(page, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA), (3, 3), 0)
    ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return cv2.imdecode(buf, 1)


class FromEnvTests(unittest.TestCase):
    def test_unset_blank_missing_and_invalid_paths_disable_the_stage(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".onnx", delete=False) as bad:
            bad.write(b"not a model")
        self.addCleanup(os.remove, bad.name)
        for value in (None, "", "   ", "C:/definitely/missing.onnx", bad.name):
            env = {} if value is None else {"QR_YOLO_ONNX": value}
            with self.subTest(value=value), patch.dict(os.environ, env, clear=False):
                if value is None:
                    os.environ.pop("QR_YOLO_ONNX", None)
                self.assertIsNone(YoloQRDetector.from_env())

    def test_loads_with_cpu_provider_only(self):
        import tempfile
        import sys
        with tempfile.NamedTemporaryFile(suffix=".onnx", delete=False) as f:
            f.write(b"x")
        self.addCleanup(os.remove, f.name)
        session = fake_session((0, 0, 50, 50), (800, 1000))
        ort = SimpleNamespace(InferenceSession=Mock(return_value=session))
        with patch.dict(os.environ, {"QR_YOLO_ONNX": f.name}), \
                patch.dict(sys.modules, {"onnxruntime": ort}):
            detector = YoloQRDetector.from_env()
        self.assertIsNotNone(detector)
        self.assertEqual(ort.InferenceSession.call_args.kwargs["providers"], ["CPUExecutionProvider"])


class LowResRecoveryTests(unittest.TestCase):
    def setUp(self):
        page, self.box = qr_page(size=240)
        self.img = degrade(page)  # plain decoding fails on this one
        self.gray = cv2.cvtColor(self.img, cv2.COLOR_BGR2GRAY)

    def test_fixture_is_really_undecodable_without_recovery(self):
        det = cv2.QRCodeDetector()
        self.assertIsNone(QREngine()._try(det, self.img))
        self.assertIsNone(QREngine()._try(det, self.gray))

    def test_recovery_passes_decode_the_top_right_corner(self):
        ih, iw = self.gray.shape
        corner = self.gray[0:int(ih * 0.45), int(iw * 0.55):iw]
        self.assertEqual(QREngine()._decode_recovery(cv2.QRCodeDetector(), corner), URL)

    def test_yolo_crop_of_a_degraded_page_is_recovered(self):
        f = 0.35
        x1, y1, x2, y2 = (int(v * f) for v in self.box)
        session = fake_session((x1, y1, x2, y2), self.img.shape[1::-1])
        result = QREngine(YoloQRDetector(session)).scan_and_verify(self.img)
        self.assertEqual(result["status"], "SCANNED")
        self.assertEqual(result["detection_method"], "yolo")
        self.assertTrue(result["domain_authenticity"])

    def test_variants_are_deterministic_and_bounded(self):
        a = [v.tobytes() for v in QREngine._recovery_variants(self.gray)]
        b = [v.tobytes() for v in QREngine._recovery_variants(self.gray)]
        self.assertEqual(a, b)
        self.assertEqual(len(a), 10)

    def test_scan_logs_one_summary_line(self):
        import io
        import contextlib
        page, _ = qr_page()
        out = io.StringIO()
        with patch.dict(os.environ, {}, clear=False), contextlib.redirect_stdout(out):
            os.environ.pop("QR_YOLO_ONNX", None)
            QREngine().scan_and_verify(page)
        lines = [l for l in out.getvalue().splitlines() if l.startswith("QR SCAN:")]
        self.assertEqual(lines, ["QR SCAN: yolo=disabled -> method=opencv"])
