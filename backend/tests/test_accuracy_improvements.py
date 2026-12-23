"""Regression tests for NPTEL /verify/NOC, SSLC/HSC normalization, YOLO QR gating,
and ONNX tamper / compressed-genuine fallback guards."""

import asyncio
import logging
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import cv2
import numpy as np

from app.core.official_verifier import OfficialVerifier
from app.core.qr_engine import QREngine
from app.core.qr_yolo import YoloQRDetector
from app.parsers import nptel_parser as n
from app.parsers.hsc_parser import HSCParser
from app.parsers.parser_utils import is_board_noise, normalize_institution_name
from app.parsers.sslc_parser import SSLCParser
from app.services.hsc_service import HSCVerificationService
from app.services.nptel_service import NPTELVerificationService, _redact_url


class FakeResp:
    def __init__(self, status=200, body=b"%PDF-1.7", headers=None):
        self.status_code = status
        self.headers = headers or {}
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_content(self, size):
        yield self._body


NOC_VERIFY_HTML = (
    b'<!doctype html><html><body>'
    b'<div class="cert"><a href="/verify/NOC-9WKG-QAZ4-50A2W/certificate.pdf" rel="nofollow">'
    b'<img src="/verify/NOC-9WKG-QAZ4-50A2W/preview.png"></a></div>'
    b'</body></html>'
)

NOC_PDF_TEXT_JOBY = (
    "JOBY JOHN\n"
    "INTRODUCTION TO LANGUAGE AND LINGUISTICS\n"
    "67%\n"
    "18.63/25 48/75\n"
    "192\n"
    "JUL-OCT 2026\n"
    "(12 week course)\n"
    "No. of credits recommended: 4Roll No: NPTEL26HS207S652104287"
)

NOC_PDF_TEXT_CHINMAYI = (
    "CHINMAYI B S\n"
    "SPORTS AND PERFORMANCE NUTRITION\n"
    "94%\n"
    "23.88/25 69.75/75\n"
    "1197\n"
    "AUG-OCT 2026\n"
    "(8 week course)\n"
    "No. of credits recommended: 3Roll No: NPTEL26HS242S652106630"
)


class NptelVerifyRedirectAndParsingTests(unittest.TestCase):
    def setUp(self):
        self.service = NPTELVerificationService()

    def test_verify_noc_302_to_beta_html_and_pdf_link_succeeds(self):
        url = "https://nptel.ac.in/verify/NOC-9WKG-QAZ4-50A2W"
        responses = [
            FakeResp(
                status=302,
                headers={
                    "Location": "https://beta.nptel.ac.in:443/verify/NOC-9WKG-QAZ4-50A2W?token=secret123",
                    "Content-Type": "text/html; charset=UTF-8",
                },
            ),
            FakeResp(
                status=200,
                body=NOC_VERIFY_HTML,
                headers={"Content-Type": "text/html; charset=utf-8"},
            ),
            FakeResp(
                status=200,
                body=b"%PDF-1.7 real-cert",
                headers={"Content-Type": "application/pdf"},
            ),
        ]
        with patch("app.services.nptel_service.requests.get", side_effect=responses) as get_mock, \
                self.assertLogs("app.services.nptel_service", level=logging.INFO) as logs:
            pdf, reason = self.service._download_pdf(url)

        self.assertEqual((pdf, reason), (b"%PDF-1.7 real-cert", ""))
        self.assertEqual(get_mock.call_count, 3)
        self.assertEqual(
            get_mock.call_args_list[2].args[0],
            "https://beta.nptel.ac.in:443/verify/NOC-9WKG-QAZ4-50A2W/certificate.pdf",
        )
        joined_logs = "\n".join(logs.output)
        self.assertIn("status=302", joined_logs)
        self.assertNotIn("secret123", joined_logs)

    def test_auth_or_non_pdf_redirect_stays_blocked_and_unverified(self):
        url = "https://nptel.ac.in/verify/NOC-9WKG-QAZ4-50A2W"
        for bad_location in (
            "https://beta.nptel.ac.in/login?next=/verify/NOC-9WKG-QAZ4-50A2W",
            "https://accounts.google.com/o/oauth2/auth",
            "https://evil.example/verify/NOC-9WKG-QAZ4-50A2W",
        ):
            with self.subTest(bad_location=bad_location), patch(
                "app.services.nptel_service.requests.get",
                side_effect=[FakeResp(status=302, headers={"Location": bad_location})],
            ) as get_mock:
                pdf, reason = self.service._download_pdf(url)
                self.assertIsNone(pdf)
                self.assertIn("not allowed", reason)
                self.assertEqual(get_mock.call_count, 1)

    def test_beta_pdf_unlabelled_layouts_parse_cleanly(self):
        f1 = n.parse(NOC_PDF_TEXT_JOBY, NOC_PDF_TEXT_JOBY)
        self.assertEqual(f1["candidate_name"], "JOBY JOHN")
        self.assertEqual(f1["course_title"], "INTRODUCTION TO LANGUAGE AND LINGUISTICS")
        self.assertEqual(f1["total_marks"], 67)
        self.assertEqual(f1["candidates_in_course"], 192)
        self.assertEqual(f1["roll_no"], "NPTEL26HS207S652104287")

        f2 = n.parse(NOC_PDF_TEXT_CHINMAYI, NOC_PDF_TEXT_CHINMAYI)
        self.assertEqual(f2["candidate_name"], "CHINMAYI B S")
        self.assertEqual(f2["course_title"], "SPORTS AND PERFORMANCE NUTRITION")
        self.assertEqual(f2["total_marks"], 94)
        self.assertEqual(f2["candidates_in_course"], 1197)
        self.assertEqual(f2["roll_no"], "NPTEL26HS242S652106630")
        self.assertTrue(f2["session_valid"])

    def test_course_title_edge_tokens_and_boilerplate_are_trimmed(self):
        self.assertEqual(
            n._trim_course_title("Introduction to Quantum Computing: Quantum Algorithms and Qiskit Wok"),
            "Introduction to Quantum Computing: Quantum Algorithms and Qiskit",
        )
        self.assertEqual(
            n._trim_course_title("GENERATIVE AI FOR COMPUTER VISION 2"),
            "GENERATIVE AI FOR COMPUTER VISION",
        )
        self.assertEqual(
            n._trim_course_title("Compiler Design Part 2"),
            "Compiler Design Part 2",
        )

    def test_awardee_band_prefers_exact_match_over_noisy_match(self):
        img = np.full((900, 1300, 3), 255, np.uint8)
        with patch.object(
            self.service.ocr_engine,
            "locate_words",
            return_value={"awarded": (200, 30), "successfully": (330, 40)},
        ), patch.object(
            self.service.ocr_engine,
            "read_crop",
            side_effect=[
                "ASHA R K LF\nASHA R K",
                "ASHA R K",
                "ASHA R K",
                "ASHA R K",
            ],
        ):
            self.assertEqual(self.service._retry_awardee_name(img, "ASHA R K"), "ASHA R K")

    def test_gcs_prefixes_parameterized_and_cohort_years_check(self):
        custom = ("/2027-apr-halltickets/certs/",)
        loc = "https://storage.googleapis.com/2027-apr-halltickets/certs/NOC27CS12S1234567.pdf"
        req = "https://archive.nptel.ac.in/c?q=NOC27CS12S1234567"
        self.assertTrue(self.service.gcs_pdf_redirect_is_safe(loc, req, prefixes=custom))
        with patch.dict(os.environ, {"NPTEL_GCS_PATH_PREFIXES": "/2027-apr-halltickets/certs/"}):
            self.assertTrue(self.service.gcs_pdf_redirect_is_safe(loc, req))

        for sess, roll, expected_year in (
            ("Jan-Apr 2024", "NPTEL24CS10S1234567", 2024),
            ("Jul-Oct 2025", "NPTEL25HS159S4586041", 2025),
            ("Aug-Oct 2026", "NPTEL26HS242S6521066", 2026),
            ("Jan-Feb 2027", "NPTEL27CS01S9988776", 2027),
        ):
            parsed = n.parse_session(sess)
            self.assertTrue(parsed["valid"], sess)
            self.assertEqual(n.roll_year(roll), expected_year)

    def test_redact_url_strips_query_and_userinfo(self):
        redacted = _redact_url("https://user:pass@storage.googleapis.com/bucket/a.pdf?X-Goog-Signature=secret")
        self.assertEqual(redacted, "https://storage.googleapis.com/bucket/a.pdf")


class InstitutionAndYoloHygieneTests(unittest.TestCase):
    def test_institution_normalization_strips_border_noise_and_tamil_bleed(self):
        self.assertEqual(
            normalize_institution_name("RH BHARATHI MATRIC HR SEC SCHOOL KS"),
            "BHARATHI MATRIC HR SEC SCHOOL",
        )
        self.assertEqual(
            normalize_institution_name("பயக PALM MATRICULATION HIGHER SECONDARY SCHOOL, KALLIKKUDI 3"),
            "PALM MATRICULATION HIGHER SECONDARY SCHOOL, KALLIKKUDI",
        )
        self.assertEqual(
            normalize_institution_name("ST. JOSEPH HR SEC SCHOOL"),
            "ST. JOSEPH HR SEC SCHOOL",
        )
        self.assertTrue(
            is_board_noise("TOR THE SECONDARY SCHOOL LEAVING CERIFICATE PUBLIC EXAMINATION AND 1")
        )

    def test_sslc_bilingual_anchor_and_hsc_institution_normalization(self):
        sslc_lines = [
            "பள்ளியின் பெயர் / NAME OF THE SCHOOL",
            "RH MALAR MATRIC HR SEC SCHOOL THANTHONIMALAI 3",
        ]
        self.assertEqual(
            SSLCParser()._extract_institution(sslc_lines),
            "MALAR MATRIC HR SEC SCHOOL THANTHONIMALAI",
        )
        bilingual_only_anchor = [
            "பள்ளியின் பெயர்",
            "பயக GOVT HR SEC SCHOOL KALLIKKUDI KS",
        ]
        self.assertEqual(
            SSLCParser()._extract_institution(bilingual_only_anchor),
            "GOVT HR SEC SCHOOL KALLIKKUDI",
        )

        hsc_lines = [
            "NAME OF THE SCHOOL",
            "RH BHARATHI MATRIC HR SEC SCHOOL KS",
        ]
        hsc_parsed = HSCParser().parse("\n".join(hsc_lines), hsc_lines)
        self.assertEqual(hsc_parsed["institution"], "BHARATHI MATRIC HR SEC SCHOOL")

        self.assertTrue(
            OfficialVerifier._school_match(
                "RH BHARATHI MATRIC HR SEC SCHOOL KS",
                "BHARATHI MATRIC HIGHER SECONDARY SCHOOL",
            )
        )

    def test_yolo_filters_non_qr_classes_and_aspect_outliers(self):
        meta = SimpleNamespace(
            custom_metadata_map={
                "names": "{0: '-', 1: 'license_banner', 2: 'qr code - v3'}"
            }
        )
        rows = [
            [320.0, 320.0, 140.0, 140.0, 0.95, 0.01, 0.02],  # class 0 ('-') -> ignored
            [200.0, 200.0, 120.0, 120.0, 0.02, 0.92, 0.03],  # class 1 (banner) -> ignored
            [500.0, 120.0, 220.0, 20.0, 0.01, 0.01, 0.96],   # class 2 but thin strip -> ignored
            [450.0, 140.0, 110.0, 110.0, 0.01, 0.02, 0.91],  # valid QR class 2 -> kept
        ] + [[0.0] * 7] * 10
        output = np.array(rows, np.float32).T[None]  # (1, 7, N)
        session = SimpleNamespace(
            get_inputs=lambda: [SimpleNamespace(name="images", shape=[1, 3, 640, 640])],
            get_modelmeta=lambda: meta,
            run=lambda names, feeds: [output],
        )
        det = YoloQRDetector(session)
        self.assertEqual(det.qr_class_ids, {2})
        boxes = det.decode_output(output, 1.0, 0, 0, 640, 640)
        self.assertEqual(len(boxes), 1)
        self.assertAlmostEqual(boxes[0][4], 0.91, places=2)


def _run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


class OnnxFallbackAndCompressionGuardTests(unittest.TestCase):
    def test_hsc_missing_onnx_falls_back_safely_and_preserves_genuine_on_compressed_match(self):
        svc = HSCVerificationService()
        img = np.full((120, 120, 3), 255, np.uint8)
        svc.load_document = AsyncMock(return_value=(img, False))
        svc.preprocess_document = Mock(return_value=img)
        svc.extract_qr = Mock(
            return_value={
                "status": "SCANNED",
                "domain_authenticity": True,
                "is_secure": True,
                "data": "https://verification.tn.gov.in/hsc/123",
            }
        )
        svc.extract_ocr = Mock(return_value={"candidate_name": "ANBU TS"})
        svc.verify_official = Mock(
            return_value=(
                {"success": True, "candidate_name": "ANBU TS"},
                {"score": 100, "checks": {"candidate_name_match": True}},
                1.0,
                False,
            )
        )
        # Simulate heavy JPEG/WhatsApp compression creating high heuristic tamper score
        svc.analyze_ai = Mock(return_value=(0.25, 0.88))

        with patch.dict(os.environ, {"HSC_TAMPER_ONNX": "C:/nonexistent/tamper_hsc.onnx"}):
            svc._tamper_scorer_ready = False
            svc._tamper_scorer = None
            res = _run_async(svc.verify(SimpleNamespace(filename="whatsapp_hsc.jpg")))

        self.assertEqual(res["final_decision"], "GENUINE")
        self.assertTrue(res["decision_details"]["compression_decoupled"])
        self.assertIsNone(res["decision_details"]["onnx_tamper_prob"])

    def test_nptel_compressed_genuine_portal_match_overrides_high_onnx_tamper(self):
        svc = NPTELVerificationService()
        img = np.full((120, 120, 3), 255, np.uint8)
        svc.load_document = AsyncMock(return_value=(img, False))
        svc.preprocess_document = Mock(return_value=img)
        svc.extract_qr = Mock(
            return_value={
                "status": "SCANNED",
                "domain_authenticity": True,
                "is_secure": True,
                "data": "https://nptel.ac.in/verify/NOC-9WKG-QAZ4-50A2W",
            }
        )
        fields = n.parse(NOC_PDF_TEXT_JOBY, NOC_PDF_TEXT_JOBY)
        fields["raw_text"] = "NPTEL"
        fields["_looks_like_nptel"] = True
        svc.read_fields = Mock(return_value=fields)
        svc.lookup_official = Mock(
            return_value={
                "attempted": True,
                "source": "pdf_text",
                "compared": True,
                "matched": True,
                "score": 100,
                "checks": {"roll_no_match": True, "candidate_name_match": True, "total_marks_match": True},
                "core_mismatch": [],
                "notes": [],
                "recovered": [],
                "portal_fields": n.parse(NOC_PDF_TEXT_JOBY, NOC_PDF_TEXT_JOBY),
                "error": None,
            }
        )
        svc.onnx_tamper = Mock(return_value=0.91)
        res = _run_async(svc.verify(SimpleNamespace(filename="NPC_110.jpeg")))
        self.assertEqual(res["final_decision"], "GENUINE")
        self.assertEqual(res["tamper_probability"], 0.91)
        self.assertTrue(res["nptel_verification"]["tamper_analysis"]["decoupled_by_official_match"])
        self.assertTrue(res["decision_details"]["compression_decoupled"])


NPC6_OCR_TEXT = """NPTEL ONLINE CERTIFICATION
This certificate is awarded to
CN MEERAKSHI S
for successfully completing the course
GENERATIVE AI FOR COMPUTER VISION
with a consolidated score of 88%
Online Assignments | 25/25 | Proctored Exam | 63/75
Total number of candidates registered in this course: 6341
JUL-OCT 2026
(12 week course)
Indian Institute of Technology Guwahati
"""
NPC6_FOOTER = "Roll No: NPTEL26CS104S1057700409 To verify No. of credits recommended: 4"


class Npc6NamePrefixAndDecisionTests(unittest.TestCase):
    def test_npc6_prefix_bleed_trimmed_and_raw_preserved(self):
        parsed = n.parse(NPC6_OCR_TEXT, NPC6_FOOTER)
        self.assertEqual(parsed["candidate_name"], "MEERAKSHI S")
        self.assertEqual(parsed["candidate_name_raw"], "CN MEERAKSHI S")
        self.assertIn("name_ocr_prefix_trimmed", parsed["name_warnings"])

        portal = {
            "candidate_name": "MEERAKSHI S",
            "course_title": "Generative AI for Computer Vision",
            "roll_no": "NPTEL26CS104S1057700409",
            "total_marks": 88,
            "institution": "Indian Institute of Technology Guwahati",
        }
        # Compare directly with un-trimmed OCR name "CN MEERAKSHI S"
        raw_ocr = dict(parsed, candidate_name="CN MEERAKSHI S")
        name_cmp = n.compare_names("CN MEERAKSHI S", "MEERAKSHI S")
        self.assertEqual(name_cmp["status"], "NEAR_MATCH")
        self.assertEqual(name_cmp["reason"], "OCR_PREFIX")
        self.assertIn("name_ocr_prefix_trimmed", name_cmp["flags"])

        cmp = n.compare_with_portal(raw_ocr, portal)
        self.assertTrue(cmp["checks"]["candidate_name_match"])
        self.assertIn("name_ocr_prefix_trimmed", cmp["notes"])
        self.assertNotIn("candidate_name_match", cmp["core_mismatch"])

        # Badge bleed tokens & token-order variants
        for variant in ("ELITE MEERAKSHI S", "NOC MEERAKSHI S", "NPTEL MEERAKSHI S", "SWAYAM MEERAKSHI S"):
            res = n.compare_names(variant, "MEERAKSHI S")
            self.assertTrue(res["match"], variant)
            self.assertEqual(res["status"], "NEAR_MATCH", variant)
        self.assertEqual(n.compare_names("S MEERAKSHI", "MEERAKSHI S")["status"], "MATCH")
        self.assertEqual(n.compare_names("ARJUN MEHTA", "MEERAKSHI S")["status"], "MISMATCH")

        # OfficialVerifier token-aware match
        self.assertTrue(OfficialVerifier._name_match("CN MEERAKSHI S", "MEERAKSHI S"))

    def test_npc6_service_returns_genuine_not_suspicious_45_and_explicit_check_statuses(self):
        from app.services.nptel_service import decide

        qr_res = {
            "status": "SCANNED",
            "domain": "nptel.ac.in",
            "domain_authenticity": True,
            "is_secure": True,
            "data": "https://nptel.ac.in/verify/NOC-TEST-1234-56789",
        }
        fields = n.parse(NPC6_OCR_TEXT, NPC6_FOOTER)
        checks = n.check_fields(fields, qr_res["data"])
        official = {
            "attempted": True,
            "compared": True,
            "matched": False,
            "core_mismatch": ["candidate_name_match"],
            "name_status": "NEAR_MATCH",
            "name_reason": "OCR_PREFIX",
            "notes": ["candidate_name_ocr_noise", "name_ocr_prefix_trimmed"],
            "checks": {"roll_no_match": True, "total_marks_match": True, "candidate_name_match": True},
        }
        verdict, confidence, _, _ = decide(qr_res, fields, checks, official, True)
        self.assertEqual(verdict, "GENUINE")
        self.assertGreaterEqual(confidence, 90)

        # Verify explicit check_statuses via service.verify()
        svc = NPTELVerificationService()
        img = np.full((120, 120, 3), 255, np.uint8)
        svc.load_document = AsyncMock(return_value=(img, False))
        svc.preprocess_document = Mock(return_value=img)
        svc.extract_qr = Mock(return_value=qr_res)
        svc.read_fields = Mock(return_value=dict(fields, raw_text="NPTEL", _looks_like_nptel=True))
        svc.lookup_official = Mock(
            return_value={
                **official,
                "source": "pdf_text",
                "score": 100,
                "recovered": [],
                "portal_fields": dict(fields, candidate_name="MEERAKSHI S"),
                "error": None,
            }
        )
        svc.onnx_tamper = Mock(return_value=None)
        res = _run_async(svc.verify(SimpleNamespace(filename="NPC_6.jpg")))
        self.assertEqual(res["final_decision"], "GENUINE")
        self.assertEqual(res["extracted_metadata"]["candidate_name_raw"], "CN MEERAKSHI S")
        cs = res["nptel_verification"]["check_statuses"]
        self.assertEqual(cs["roll_format"], "pass")
        self.assertEqual(cs["qr_matches_roll"], "not_applicable")

    def test_decision_engine_soft_name_only_mismatch_avoids_suspicious(self):
        from app.decision.decision_engine import DecisionEngine

        out = DecisionEngine().evaluate(
            qr_result={"domain_authenticity": True, "is_secure": True},
            comparison={
                "score": 80,
                "checks": {
                    "roll_no_match": True,
                    "reg_no_match": True,
                    "total_marks_match": True,
                    "institution_match": True,
                    "candidate_name_match": False,
                },
            },
            ai_score=0.5,
            tamper_score=0.4,
            cnn_probability=0.2,
            rf_result={"confidence": 0.4},
        )
        self.assertEqual(out["decision"], "GENUINE")
        self.assertEqual(out["risk"], "LOW")
        self.assertIn("candidate_name_ocr_noise", out["details"]["soft_warnings"])

    def test_npc6_portal_100_match_with_missing_ocr_roll_returns_genuine(self):
        from app.services.nptel_service import decide

        qr_res = {
            "status": "SCANNED",
            "domain": "nptel.ac.in",
            "domain_authenticity": True,
            "is_secure": True,
            "data": "https://nptel.ac.in/verify/NOC-FG18-1ZQK-5VK65",
        }
        fields = dict(n.parse(NPC6_OCR_TEXT, ""), roll_no=None)
        checks = n.check_fields(fields, qr_res["data"])
        official = {
            "attempted": True,
            "compared": True,
            "matched": False,
            "score": 100,
            "checks": {
                "roll_no_match": None,
                "candidate_name_match": True,
                "course_title_match": True,
                "total_marks_match": True,
                "institution_match": None,
            },
            "core_mismatch": [],
            "notes": [],
            "recovered": [],
            "portal_fields": {
                "candidate_name": "MEERAKSHI S",
                "course_title": "GENERATIVE AI FOR COMPUTER VISION",
                "roll_no": "NPTEL26CS104S1057700409",
                "total_marks": 88,
            },
        }
        with self.assertLogs("app.services.nptel_service", level=logging.INFO) as logs:
            verdict, confidence, reason, explanation = decide(qr_res, fields, checks, official, True)

        self.assertEqual(verdict, "GENUINE")
        self.assertEqual(confidence, 90)
        self.assertIn("roll no", reason)
        self.assertTrue(any("roll no" in line and "corroborated" in line for line in explanation))
        self.assertTrue(any("missing OCR fields=[roll_no]" in line for line in logs.output))


class Npc7Npc10Npc17RegressionTests(unittest.TestCase):
    def setUp(self):
        self.service = NPTELVerificationService()

    def test_npc7_cw_prefix_and_g_vs_c_roll_confusable_returns_genuine(self):
        from app.services.nptel_service import decide

        ocr_text = """NPTEL ONLINE CERTIFICATION
This certificate is awarded to
CW: DEVANAND K
for successfully completing the course
GENERATIVE AI FOR COMPUTER VISION
with a consolidated score of 81%
Online Assignments | 25/25 | Proctored Exam | 55.5/75
Total number of candidates registered in this course: 6341
JUL-OCT 2026
(12 week course)
"""
        footer = "Roll No: NPTEL26GS104S1074100698"
        fields = n.parse(ocr_text, footer)
        self.assertEqual(fields["candidate_name"], "DEVANAND K")
        self.assertEqual(fields["candidate_name_raw"], "CW: DEVANAND K")
        self.assertIn("name_ocr_prefix_trimmed", fields["name_warnings"])
        self.assertEqual(fields["roll_no"], "NPTEL26GS104S1074100698")
        self.assertEqual(fields["roll_no_raw"], "NPTEL26GS104S1074100698")

        portal = {
            "candidate_name": "DEVANAND K",
            "course_title": "GENERATIVE AI FOR COMPUTER VISION",
            "roll_no": "NPTEL26CS104S1074100698",
            "total_marks": 81,
        }
        cmp = n.compare_with_portal(fields, portal, qr_url="https://nptel.ac.in/verify/NOC-PXET-9DGJ-9YDKM")
        self.assertTrue(cmp["checks"]["roll_no_match"])
        self.assertTrue(cmp["checks"]["candidate_name_match"])
        self.assertEqual(cmp["roll_status"], "NEAR_MATCH")
        self.assertEqual(cmp["roll_reason"], "OCR_CONFUSABLE")
        self.assertIn("roll_no_ocr_noise", cmp["notes"])
        self.assertEqual(cmp["core_mismatch"], [])

        qr_res = {
            "status": "SCANNED",
            "domain": "nptel.ac.in",
            "domain_authenticity": True,
            "is_secure": True,
            "data": "https://nptel.ac.in/verify/NOC-PXET-9DGJ-9YDKM",
        }
        official = {
            "attempted": True,
            "compared": True,
            "matched": bool(cmp["core_match"] and not cmp["any_mismatch"]),
            "score": cmp["score"],
            "checks": cmp["checks"],
            "core_mismatch": cmp["core_mismatch"],
            "notes": cmp["notes"],
            "recovered": [],
            "name_status": cmp["name_status"],
            "name_reason": cmp["name_reason"],
            "roll_status": cmp["roll_status"],
            "roll_reason": cmp["roll_reason"],
            "portal_fields": portal,
        }
        verdict, confidence, _, _ = decide(qr_res, fields, n.check_fields(fields, qr_res["data"]), official, True)
        self.assertEqual(verdict, "GENUINE")
        self.assertEqual(confidence, 90)

    def test_npc10_footer_roll_retry_and_archive_index_302_stays_unverified(self):
        img = np.full((900, 1300, 3), 255, np.uint8)
        qr_url = "https://nptel.ac.in/noc/E_Certificate/NPTEL25CS117S57110008510972293"
        with patch.object(
            self.service.ocr_engine,
            "read_crop",
            side_effect=[
                "unrelated noise",
                "Roll No: NPTEL25CS117S571100085",
            ],
        ):
            roll, raw = self.service._retry_footer_roll(img, qr_url=qr_url)
        self.assertEqual(roll, "NPTEL25CS117S571100085")
        self.assertEqual(raw, "NPTEL25CS117S571100085")

        # archive.nptel.ac.in returns 302 to generic landing page /noc/Ecertificate/
        iframe_html = (
            b'<!doctype html><html><body>'
            b'<iframe src="https://archive.nptel.ac.in/noc/E_Certificate/NPTEL25CS117S57110008510972293"></iframe>'
            b'</body></html>'
        )
        responses = [
            FakeResp(status=200, body=iframe_html, headers={"Content-Type": "text/html"}),
            FakeResp(
                status=302,
                headers={
                    "Location": "https://archive.nptel.ac.in/noc/Ecertificate/?ref=secret",
                    "Content-Type": "text/html",
                },
            ),
            # the same-portal landing page is followed once, but it links to no PDF
            FakeResp(status=200, body=b"<html><body>Search a certificate</body></html>",
                     headers={"Content-Type": "text/html"}),
        ]
        with patch("app.services.nptel_service.requests.get", side_effect=responses), \
                self.assertLogs("app.services.nptel_service", level=logging.INFO) as logs:
            pdf, reason = self.service._download_pdf(qr_url)

        self.assertIsNone(pdf)
        self.assertIn("did not return a PDF", reason)
        joined = "\n".join(logs.output)
        self.assertIn("no single safe PDF link", joined)
        self.assertIn("https://archive.nptel.ac.in/noc/Ecertificate/", joined)
        self.assertNotIn("secret", joined)

    def test_npc17_extra_g_in_roll_with_100_match_returns_genuine_90(self):
        from app.services.nptel_service import decide

        ocr_text = """NPTEL ONLINE CERTIFICATION
This certificate is awarded to
ASHA LATA
for successfully completing the course
FUNDAMENTALS OF GENERATIVE AI AND LARGE LANGUAGE MODELS: THEORY AND PRACTICE
with a consolidated score of 75%
Online Assignments | 25/25 | Proctored Exam | 49.5/75
Total number of candidates registered in this course: 7532
JUL-OCT 2026
(12 week course)
"""
        footer = "Roll No: NPTEL26CGS95S573301119"
        fields = n.parse(ocr_text, footer)
        portal = {
            "candidate_name": "ASHA LATA",
            "course_title": "FUNDAMENTALS OF GENERATIVE AI AND LARGE LANGUAGE MODELS: THEORY AND PRACTICE",
            "roll_no": "NPTEL26CS95S573301119",
            "total_marks": 75,
        }
        qr_url = "https://nptel.ac.in/verify/NOC-Q815-RKMM-0X7YJ"
        cmp = n.compare_with_portal(fields, portal, qr_url=qr_url)
        self.assertTrue(cmp["checks"]["roll_no_match"])
        self.assertEqual(cmp["roll_status"], "NEAR_MATCH")
        self.assertEqual(cmp["roll_reason"], "OCR_SINGLE_CHAR")
        self.assertIn("roll_no_ocr_noise", cmp["notes"])

        qr_res = {
            "status": "SCANNED",
            "domain": "nptel.ac.in",
            "domain_authenticity": True,
            "is_secure": True,
            "data": qr_url,
        }
        official = {
            "attempted": True,
            "compared": True,
            "matched": bool(cmp["core_match"] and not cmp["any_mismatch"]),
            "score": cmp["score"],
            "checks": cmp["checks"],
            "core_mismatch": cmp["core_mismatch"],
            "notes": cmp["notes"],
            "recovered": [],
            "name_status": cmp["name_status"],
            "name_reason": cmp["name_reason"],
            "roll_status": cmp["roll_status"],
            "roll_reason": cmp["roll_reason"],
            "portal_fields": portal,
        }
        verdict, confidence, _, _ = decide(qr_res, fields, n.check_fields(fields, qr_url), official, True)
        self.assertEqual(verdict, "GENUINE")
        self.assertEqual(confidence, 90)

    def test_genuine_roll_mismatch_and_qr_conflict_still_return_fake(self):
        from app.services.nptel_service import decide

        # Serial number differs (even by 1 digit) -> MISMATCH
        r_serial = n.compare_rolls("NPTEL25HS159S458604128", "NPTEL25HS159S458604129")
        self.assertEqual(r_serial["status"], "MISMATCH")
        self.assertFalse(r_serial["match"])

        # Completely different serial -> MISMATCH
        r_diff = n.compare_rolls("NPTEL25HS159S111111111", "NPTEL25HS159S458604129")
        self.assertEqual(r_diff["status"], "MISMATCH")
        self.assertFalse(r_diff["match"])

        # QR URL embeds a conflicting roll number -> QR_CONFLICT
        r_qr = n.compare_rolls(
            "NPTEL26GS104S1074100698",
            "NPTEL26CS104S1074100698",
            qr_url="https://nptel.ac.in/noc/E_Certificate/NPTEL26CS104S9999999990001",
        )
        self.assertEqual(r_qr["status"], "MISMATCH")
        self.assertEqual(r_qr["reason"], "QR_CONFLICT")

        # decide() must still emit FAKE (30%) on a hard roll_no_match mismatch
        qr_res = {
            "status": "SCANNED",
            "domain": "nptel.ac.in",
            "domain_authenticity": True,
            "is_secure": True,
            "data": "https://nptel.ac.in/verify/NOC-Q815-RKMM-0X7YJ",
        }
        official = {
            "attempted": True,
            "compared": True,
            "matched": False,
            "core_mismatch": ["roll_no_match"],
            "roll_status": "MISMATCH",
            "roll_reason": "DIFFERS",
            "checks": {"roll_no_match": False, "candidate_name_match": True, "total_marks_match": True},
        }
        verdict, confidence, _, _ = decide(qr_res, {"roll_no": "NPTEL25HS159S111111111"}, {}, official, True)
        self.assertEqual(verdict, "FAKE")
        self.assertEqual(confidence, 30)
