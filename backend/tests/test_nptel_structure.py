import os
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from app.core.nptel_structure import has_critical, structural_flags  # noqa: E402
from app.services.nptel_service import tamper_gate  # noqa: E402
from generate_tamper_dataset import (  # noqa: E402
    certificate_key, check_no_leakage, hard_authentic, merge_groups)


def page(header=True, footer=True, footer_side="left", bar=True, h=1000, w=1400):
    """A synthetic NPTEL-like page: header text, awardee line, score table, red footer bar with roll."""
    img = np.full((h, w, 3), 250, np.uint8)
    if header:
        cv2.putText(img, "NPTEL ONLINE CERTIFICATION", (300, 110), cv2.FONT_HERSHEY_DUPLEX, 2.0, (30, 30, 30), 4)
        cv2.rectangle(img, (80, 40), (230, 150), (40, 40, 200), -1)
    cv2.putText(img, "This certificate is awarded to", (350, 330), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (30, 30, 30), 3)
    cv2.putText(img, "ASHA LATA", (450, 400), cv2.FONT_HERSHEY_DUPLEX, 2.2, (30, 30, 30), 4)
    for k in range(5):
        cv2.putText(img, "Assignments | 24/25 | Exam | 50/75", (200, 520 + k * 60),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.3, (30, 30, 30), 3)
    if footer:
        if bar:
            cv2.rectangle(img, (0, int(h * 0.93)), (w, h), (40, 40, 190), -1)
        x = 40 if footer_side == "left" else w - 620
        cv2.putText(img, "Roll No: NPTEL26CS89S455301845", (x, int(h * 0.97)),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255) if bar else (30, 30, 30), 3)
    return img


def codes(flags):
    return {f["code"] for f in flags}


class StructuralFlagTests(unittest.TestCase):
    def test_normal_page_has_no_warnings(self):
        flags = structural_flags(page())
        self.assertEqual([f for f in flags if f["severity"] != "info"], [])

    def test_missing_footer_is_critical_only_when_roll_unreadable(self):
        flags = structural_flags(page(footer=False), roll_readable=False)
        self.assertIn("roll_footer_missing", codes(flags))
        self.assertTrue(has_critical(flags))
        soft = structural_flags(page(footer=False), roll_readable=True)
        self.assertIn("roll_footer_missing", codes(soft))
        self.assertFalse(has_critical(soft))

    def test_blank_header_is_critical(self):
        flags = structural_flags(page(header=False))
        self.assertIn("header_band_missing", codes(flags))
        self.assertTrue(has_critical(flags))

    def test_shifted_footer_is_flagged(self):
        self.assertIn("roll_footer_shifted", codes(structural_flags(page(footer_side="right"))))

    def test_survives_heavy_jpeg_compression(self):
        ok, buf = cv2.imencode(".jpg", page(), [cv2.IMWRITE_JPEG_QUALITY, 25])
        squashed = cv2.imdecode(buf, 1)
        self.assertEqual([f for f in structural_flags(squashed) if f["severity"] != "info"], [])
        ok, buf = cv2.imencode(".jpg", page(header=False), [cv2.IMWRITE_JPEG_QUALITY, 25])
        self.assertIn("header_band_missing", codes(structural_flags(cv2.imdecode(buf, 1))))

    def test_tiny_or_missing_images_are_not_judged(self):
        self.assertEqual(structural_flags(None), [])
        self.assertEqual(structural_flags(np.full((100, 100, 3), 255, np.uint8)), [])


class GateWithStructuralFlagsTests(unittest.TestCase):
    CRIT = [{"code": "roll_footer_missing", "severity": "critical", "detail": "The footer band is empty."}]

    def gate(self, verdict, prob, match=False, compared=False, flags=None):
        return tamper_gate(verdict, 70, "r", ["n"], prob, 0.74, match, compared, flags)

    def test_portal_confirmed_stays_genuine_despite_flags_and_score(self):
        v, c, _, _, info = self.gate("GENUINE", 0.95, match=True, compared=True, flags=self.CRIT)
        self.assertEqual(v, "GENUINE")
        self.assertEqual(info["status"], "telemetry_overridden_by_portal")

    def test_unverified_escalates_on_critical_flag_without_a_model(self):
        v, _, _, expl, info = self.gate("UNVERIFIED", None, flags=self.CRIT)
        self.assertEqual(v, "SUSPICIOUS")
        self.assertIsNone(info)
        self.assertIn("Layout check", expl[-1])

    def test_unverified_with_only_warning_flags_and_low_score_stays(self):
        warn = [{"code": "roll_footer_shifted", "severity": "warning", "detail": "x"}]
        self.assertEqual(self.gate("UNVERIFIED", 0.3, flags=warn)[0], "UNVERIFIED")

    def test_score_alone_still_escalates_and_other_verdicts_are_untouched(self):
        self.assertEqual(self.gate("UNVERIFIED", 0.8)[0], "SUSPICIOUS")
        self.assertEqual(self.gate("FAKE", 0.1, flags=self.CRIT)[0], "FAKE")
        self.assertEqual(self.gate("UNVERIFIED", 0.1, compared=True, flags=self.CRIT)[0], "UNVERIFIED")


class GroupSplitTests(unittest.TestCase):
    def test_certificate_key_unifies_noc_and_nptel_spellings(self):
        a = certificate_key("https://nptel.ac.in/noc/E_Certificate/NOC26CS89S45530184503226620")
        b = certificate_key("Roll No: NPTEL26CS89S455301845")
        self.assertEqual(a, b)
        self.assertIsNone(certificate_key("https://example.com/none"))

    def test_same_certificate_in_different_files_shares_one_group(self):
        group_of = {"a": "a", "b": "b", "c": "c", "d": "d"}
        key_of = {"a": "NPTEL26CS89S4553018", "b": "NPTEL26CS89S4553018", "c": None, "d": "NPTEL25XX1S1111111"}
        merged = merge_groups(group_of, key_of)
        self.assertEqual(merged["a"], merged["b"])
        self.assertNotEqual(merged["a"], merged["c"])
        self.assertNotEqual(merged["a"], merged["d"])

    def test_leak_check_catches_a_certificate_in_both_splits(self):
        rows = [{"group_id": "g1", "doc_id": "a", "split": "train"},
                {"group_id": "g2", "doc_id": "b", "split": "val"}]
        check_no_leakage(rows, {"a": "K1", "b": "K2"})  # fine
        with self.assertRaises(RuntimeError):
            check_no_leakage(rows, {"a": "K1", "b": "K1"})
        with self.assertRaises(RuntimeError):
            check_no_leakage(rows + [{"group_id": "g1", "doc_id": "a", "split": "val"}], {})

    def test_hard_authentic_is_a_decodable_jpeg_in_range(self):
        import random
        for seed in range(6):  # includes the re-capture branch
            data, q1, q2 = hard_authentic(page(h=600, w=800), random.Random(seed))
            self.assertTrue(60 <= q1 <= 85 and 60 <= q2 <= 85)
            decoded = cv2.imdecode(np.frombuffer(data, np.uint8), 1)
            self.assertEqual(decoded.ndim, 3)
            self.assertGreaterEqual(min(decoded.shape[:2]), 300)


if __name__ == "__main__":
    unittest.main()


# ---- forensic summary, serialization and source_type splits ---------------------------------

import json  # noqa: E402
import tempfile  # noqa: E402
from unittest import mock  # noqa: E402

from app.services.nptel_service import build_forensic_summary  # noqa: E402


TAMPER_HIGH = {"source": "onnx_ela", "probability": 0.92, "threshold": 0.74, "flagged": True,
               "status": "telemetry_overridden_by_portal", "decoupled_by_official_match": True}
QR_GOOD = {"domain_authenticity": True, "is_secure": True}
CRIT = [{"code": "header_band_missing", "severity": "critical", "detail": "Header is empty."}]


class ForensicSummaryTests(unittest.TestCase):
    def test_portal_confirmed_is_low_and_marked_protected(self):
        s = build_forensic_summary(TAMPER_HIGH, CRIT, QR_GOOD, {"compared": True, "matched": True,
                                   "roll_status": "MATCH"}, True, "GENUINE")
        self.assertEqual(s["risk_level"], "low")
        self.assertTrue(s["protected_by_portal"])
        self.assertIn("do not override the portal", s["summary"])
        self.assertTrue(s["signals"]["qr_portal"]["portal_matched"])
        self.assertEqual(s["signals"]["ela"]["probability"], 0.92)
        self.assertEqual(s["signals"]["structure"]["critical"], ["header_band_missing"])

    def test_escalated_without_portal_is_elevated(self):
        t = dict(TAMPER_HIGH, status="escalated", decoupled_by_official_match=False)
        s = build_forensic_summary(t, [], QR_GOOD, {"compared": False, "matched": False}, False, "SUSPICIOUS")
        self.assertEqual(s["risk_level"], "elevated")
        self.assertFalse(s["protected_by_portal"])

    def test_flag_without_escalation_is_review_and_clean_is_low(self):
        warn = [{"code": "roll_footer_shifted", "severity": "warning", "detail": "x"}]
        self.assertEqual(build_forensic_summary(None, warn, QR_GOOD, {}, False, "UNVERIFIED")["risk_level"], "review")
        clean = build_forensic_summary(None, [], QR_GOOD, {}, False, "UNVERIFIED")
        self.assertEqual(clean["risk_level"], "low")
        self.assertEqual(clean["signals"]["ela"]["status"], "not_available")

    def test_summary_and_flags_are_json_serialisable(self):
        s = build_forensic_summary(TAMPER_HIGH, structural_flags(page(header=False)), QR_GOOD, {}, False, "UNVERIFIED")
        self.assertEqual(json.loads(json.dumps(s))["signals"]["structure"]["status"], "critical")
        for f in structural_flags(page(header=False)):
            self.assertEqual(set(f), {"code", "severity", "detail"})
            self.assertIn(f["severity"], {"critical", "warning", "info"})
            json.dumps(f)


class ServiceFieldsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import test_nptel as T
        cls.T = T
        cls.helper = T.ServiceTests("run_verify")
        cls.helper.service = T.NPTELVerificationService()

    def setUp(self):
        import asyncio
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)

    def tearDown(self):
        self._loop.close()

    def test_response_carries_flags_and_summary_and_portal_protection_holds(self):
        svc = self.helper.service
        with mock.patch.object(svc, "onnx_tamper", return_value=0.92), \
                mock.patch.object(svc, "onnx_tamper_threshold", return_value=0.74):
            res, _ = self.helper.run_with_portal(dict(self.T.ServiceTests.PORTAL))
        nv = res["nptel_verification"]
        self.assertEqual(res["final_decision"], "GENUINE")
        self.assertTrue(res["decision_details"]["compression_decoupled"])
        self.assertIsInstance(nv["structural_flags"], list)
        self.assertEqual(nv["forensic_summary"]["risk_level"], "low")
        self.assertTrue(nv["forensic_summary"]["protected_by_portal"])
        json.dumps(nv)

    def test_unverified_without_portal_escalates_and_summary_says_elevated(self):
        svc = self.helper.service
        with mock.patch.object(svc, "onnx_tamper", return_value=0.9), \
                mock.patch.object(svc, "onnx_tamper_threshold", return_value=0.74):
            res, _ = self.helper.run_with_portal(None, download=(None, "Portal unreachable."))
        self.assertEqual(res["final_decision"], "SUSPICIOUS")
        self.assertEqual(res["nptel_verification"]["forensic_summary"]["risk_level"], "elevated")

    def test_ocr_caution_has_no_name_typo(self):
        from app.services.nptel_service import decide
        official = {"compared": True, "matched": False, "core_mismatch": [], "checks": {},
                    "notes": ["candidate_name_ocr_noise", "course_title_ocr_noisy"]}
        qr = {"status": "SCANNED", "domain_authenticity": True, "is_secure": True, "data": "https://nptel.ac.in/x"}
        _, _, _, notes = decide(qr, {"roll_no": None}, {}, official, True)
        text = " ".join(notes)
        self.assertIn("candidate name", text)
        self.assertNotIn("namee", text)
        self.assertNotIn("namey", text)


class SourceTypeSplitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from generate_tamper_dataset import generate
        root = tempfile.mkdtemp(prefix="tamper_src_")
        inp = os.path.join(root, "in")
        os.makedirs(inp)
        for i in range(9):
            img = page(h=500, w=700)
            cv2.putText(img, "doc %d" % i, (60 + 7 * i, 250 + 11 * i), cv2.FONT_HERSHEY_SIMPLEX, 1.2 + i / 10, (0, 0, 0), 3)
            cv2.rectangle(img, (40 + 20 * i, 380), (90 + 20 * i, 430), (10 * i, 120, 255 - 20 * i), -1)
            cv2.imencode(".jpg", img)[1].tofile(os.path.join(inp, "NPC_%d.jpg" % i))
        cls.out = os.path.join(root, "out")
        cls.summary = generate("nptel", inp, cls.out, seed=5, authentic_per_doc=1, tampered_per_doc=1,
                               hard=True, hard_per_doc=2, realistic=True, realistic_per_doc=2)
        import csv
        with open(os.path.join(cls.out, "manifest.csv"), newline="") as fh:
            cls.rows = list(csv.DictReader(fh))

    def test_every_row_has_source_type_and_group(self):
        self.assertEqual({r["source_type"] for r in self.rows},
                         {"authentic", "hard_authentic", "synthetic_edit", "realistic_edit"})
        self.assertTrue(all(r["cert_group_id"] for r in self.rows))
        for r in self.rows:
            self.assertEqual(int(r["label"]), 1 if r["source_type"] in ("synthetic_edit", "realistic_edit") else 0)

    def test_hard_authentic_is_compressed_authentic_and_in_range(self):
        hard = [r for r in self.rows if r["source_type"] == "hard_authentic"]
        self.assertTrue(hard)
        for r in hard:
            self.assertEqual(r["compressed_authentic"], "1")
            self.assertTrue(60 <= int(r["q2"]) <= 85)

    def test_no_certificate_group_appears_in_both_splits_for_any_source_type(self):
        splits = {}
        for r in self.rows:
            splits.setdefault(r["cert_group_id"], set()).add(r["split"])
        self.assertTrue(all(len(v) == 1 for v in splits.values()))
        self.assertEqual(self.summary["leakage_check"], "ok")
        self.assertEqual(sum(self.summary["by_source_type"].values()), len(self.rows))

    def test_realistic_edits_have_masks(self):
        for r in self.rows:
            if r["source_type"] == "realistic_edit":
                self.assertTrue(os.path.isfile(os.path.join(self.out, r["mask"])))
