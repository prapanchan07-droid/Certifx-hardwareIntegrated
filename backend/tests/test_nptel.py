"""NPTEL parsing, decision logic, API route and the grouped dataset generator."""

import asyncio
import csv
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.core.auth import CurrentUser, require_user
from app.core.qr_engine import QREngine
from app.main import app
from app.parsers import nptel_parser as n
from app.routers import academic
from app.services import nptel_service
from app.services.nptel_service import NPTELVerificationService, decide
from scripts import generate_nptel_synthetic as gen

PAGE = """NPTEL ONLINE CERTIFICATION
This certificate is awarded to
VANI SHUKLA
for successfully completing the course
Soft Skills
with a consolidated score of 81 %
Online Assignments 23.44/25 Proctored Exam 57.75/75
Jul-Oct 2025
Indian Institute of Technology Roorkee
"""
FOOTER = "Roll No: NPTEL25HS159S458604129 To verify No. of credits recommended: 3 or 4"
# Reconstructed from the described layout (the original snippet was not attached):
# the official PDF's text layer, bare lines in layout order, no labels, no institute.
BARE_PDF = """NPTEL Online Certification
(Funded by the MoE, Govt. of India)
Elite
Jan-Apr 2026
(12 week course)
Introduction to Quantum Computing: Quantum Algorithms and
Qiskit
VIDUSHA L S
15.92/25 36.65/75
53
2746
NPTEL26CS89S455301845
"""
GOOD_URL = "https://nptel.ac.in/noc/E_Certificate/NPTEL25HS159S45860412910953725"


def qr(url=GOOD_URL):
    return QREngine(allowed_domains=n.NPTEL_DOMAINS).verify_domain(url)


class ParserTests(unittest.TestCase):
    def test_fields_are_read(self):
        f = n.parse(PAGE, FOOTER)
        self.assertEqual(f["candidate_name"], "VANI SHUKLA")
        self.assertEqual(f["course_title"], "Soft Skills")
        self.assertEqual(f["roll_no"], "NPTEL25HS159S458604129")
        self.assertEqual((f["session"], f["session_year"], f["session_valid"]), ("Jul-Oct 2025", 2025, True))
        self.assertEqual((f["total_marks"], f["assignment_score"], f["exam_score"]), (81, 23.44, 57.75))
        self.assertEqual(f["credits"], "3 or 4")

    def test_name_debris_is_removed(self):
        self.assertEqual(n.clean_name("& VANI SHUKLA &"), "VANI SHUKLA")
        self.assertEqual(n.clean_name("VINISHRAJ R ee a"), "VINISHRAJ R")
        self.assertEqual(n.clean_name("DHIVYA PRIYA E L"), "DHIVYA PRIYA E L")
        self.assertIsNone(n.clean_name("ee a &"))

    def test_roll_ocr_confusions(self):
        self.assertEqual(n.normalize_roll("Roll No: NPTEL26EE1315472302258"), "NPTEL26EE131S472302258")
        self.assertEqual(n.normalize_roll("nptel 25 hs159 s 458604129"), "NPTEL25HS159S458604129")
        for bad in (None, "", "ROLL 12345", "NPTEL25"):
            self.assertIsNone(n.normalize_roll(bad))

    def test_sessions(self):
        self.assertTrue(n.parse_session("Jan-Apr 2026")["valid"])
        self.assertTrue(n.parse_session("JUL-DEC 2024")["valid"])
        self.assertFalse(n.parse_session("Oct-Jul 2025")["valid"])
        self.assertFalse(n.parse_session("Mar-Sep 2025")["valid"])
        self.assertIsNone(n.parse_session("no session here"))

    def test_qr_url_shapes(self):
        self.assertEqual(n.parse_qr_url(GOOD_URL)["kind"], "e_certificate")
        self.assertEqual(n.parse_qr_url("https://nptel.ac.in/verify/NOC-CJN3-0WDV-66HKE")["kind"], "verify_code")
        self.assertIsNone(n.parse_qr_url("https://nptel.ac.in/other")["kind"])

    def test_noc_urls_normalise_to_the_nptel_roll(self):
        url = "https://nptel.ac.in/noc/E_Certificate/NOC26CS89S45530184503226620"
        parsed = n.parse_qr_url(url)
        self.assertEqual(parsed["kind"], "e_certificate")
        self.assertEqual(parsed["roll_prefix"], "NPTEL26CS89S45530184503226620")
        f = dict(n.parse(PAGE, FOOTER), roll_no="NPTEL26CS89S455301845")
        self.assertTrue(n.check_fields(f, url)["qr_matches_roll"])
        wrong = dict(f, roll_no="NPTEL26CS89S999999999")
        self.assertFalse(n.check_fields(wrong, url)["qr_matches_roll"])
        self.assertEqual(n.normalize_roll("NOC26CS89S455301845"), "NPTEL26CS89S455301845")

    def test_consistency_checks(self):
        f = n.parse(PAGE, FOOTER)
        checks = n.check_fields(f, GOOD_URL)
        self.assertTrue(all(v is True for v in checks.values()), checks)
        f2 = dict(f, total_marks=95)
        self.assertFalse(n.check_fields(f2)["score_adds_up"])
        f3 = dict(f, session_year=2023)
        self.assertFalse(n.check_fields(f3)["roll_matches_session_year"])
        other = "https://nptel.ac.in/noc/E_Certificate/NPTEL25CS117S57110008510972293"
        self.assertFalse(n.check_fields(f, other)["qr_matches_roll"])


class BareLinePdfTests(unittest.TestCase):
    def test_every_field_is_read_from_the_unlabelled_layout(self):
        f = n.parse(BARE_PDF, BARE_PDF)
        self.assertEqual(f["candidate_name"], "VIDUSHA L S")
        self.assertEqual(f["course_title"], "Introduction to Quantum Computing: Quantum Algorithms and Qiskit")
        self.assertEqual((f["assignment_score"], f["exam_score"]), (15.92, 36.65))
        self.assertEqual(f["total_marks"], 53)
        self.assertEqual(f["candidates_in_course"], 2746)
        self.assertEqual(f["roll_no"], "NPTEL26CS89S455301845")
        self.assertEqual((f["session"], f["session_year"], f["session_valid"]), ("Jan-Apr 2026", 2026, True))

    def test_institution_stays_none_not_empty(self):
        f = n.parse(BARE_PDF, BARE_PDF)
        self.assertIsNone(f["institution"])
        self.assertIsNone(f["credits"])

    def test_internal_checks_pass_on_the_pdf_fields(self):
        checks = n.check_fields(n.parse(BARE_PDF, BARE_PDF))
        self.assertFalse(any(v is False for v in checks.values()), checks)
        self.assertTrue(checks["score_adds_up"])  # 15.92 + 36.65 = 52.57 vs 53

    def test_labelled_text_is_unaffected_by_the_fallback(self):
        f = n.parse(PAGE, FOOTER)
        self.assertEqual((f["candidate_name"], f["course_title"], f["total_marks"]),
                         ("VANI SHUKLA", "Soft Skills", 81))
        self.assertIsNone(f["candidates_in_course"])

    def test_header_lines_are_never_taken_as_the_name(self):
        text = "(12 week course)\nNPTEL ONLINE CERTIFICATION\n15.92/25 36.65/75\n53\nNPTEL26CS89S455301845"
        self.assertIsNone(n.parse(text, text)["candidate_name"])

    def test_single_line_block_is_the_name_when_short_and_upper_case(self):
        text = "(12 week course)\nRAHUL KUMAR\n20.5/25 40/75\n61\n100\nNPTEL26CS89S455301845"
        f = n.parse(text, text)
        self.assertEqual((f["candidate_name"], f["total_marks"], f["candidates_in_course"]),
                         ("RAHUL KUMAR", 61, 100))
        self.assertIsNone(f["course_title"])

    def test_explicit_score_wins_over_the_bare_integer(self):
        text = BARE_PDF.replace("Qiskit\n", "Qiskit\nwith a consolidated score of 54 %\n")
        self.assertEqual(n.parse(text, text)["total_marks"], 54)

    def test_missing_institution_is_not_compared_and_does_not_block_a_match(self):
        portal = n.parse(BARE_PDF, BARE_PDF)
        uploaded = dict(portal, institution="Indian Institute of Technology Madras",
                        candidate_name="VIDUSHA L S F")  # OCR debris
        cmp = n.compare_with_portal(uploaded, portal)
        self.assertIsNone(cmp["checks"]["institution_match"])
        self.assertTrue(cmp["core_match"])
        self.assertFalse(cmp["any_mismatch"])
        self.assertEqual(cmp["score"], 100)

    def test_pdf_text_layer_round_trips_through_the_service(self):
        try:
            import fitz
        except ImportError:
            self.skipTest("PyMuPDF not installed")
        doc = fitz.open()
        page = doc.new_page(width=600, height=800)
        for i, line in enumerate(BARE_PDF.splitlines()):
            page.insert_text((40, 60 + 22 * i), line, fontsize=10)
        fields, source = NPTELVerificationService()._portal_fields(doc.tobytes())
        self.assertEqual(source, "pdf_text")
        self.assertEqual(fields["candidate_name"], "VIDUSHA L S")
        self.assertEqual(fields["total_marks"], 53)
        self.assertEqual(fields["candidates_in_course"], 2746)
        self.assertIsNone(fields["institution"])


# OCR fixtures in the shapes seen across the dataset (fictional people).
OCR_4WEEK = """hyd
gSZE NPTEL ONLINE CERTIFICATION a
AN = (Funded by the MoE, Govt. of India) Skill India
This certificate is awarded to a :
ASHA R K Ed ey
for successfully comp leting the course ~
Introduction to Quantum Computing: Quantum |
Algorithms and Qiskit
with a consolidated score of 53 %
Online Assignments | 15.92/25 | Proctored Exam | 36.65/75
Total number of candidates certified in this course: 2746
Prof. Andrew Thangaraj Jan-Feb 2026 Prof. Vignesh Muthuvijayan
Centre for Outreach and Digital Education, IITM (4 week course) IIT Madras
Indian Institute of Technology Madras swayalin
Roll No: NPTEL26CS89S455301845 To verify the certificate No. of credits recommended: 2
"""
OCR_PHOTO_DEBRIS = """This certificate is awarded to
la
S MEERA IYER K
awe for successfully completing the course
GENERATIVE Al FOR COMPUTER VISION � 2
with a consolidated score of 81%
Online Assignments | 25/25 | Proctored Exam | 55.5/75
Total number of candidates registered in this course: 6341
JUL-OCT 2026 Coordinator
(12 week course) IIT Guwahati
Indian Institute of Technology Guwahati swayaim
"""
OCR_DROPPED_MARKERS = """This certificate is awarded to
\\ FR e
THE JOY OF COMPUTING USING PYTHON
with a consolidated score of 93%
Online sige
Prof. Andrew Thangaraj JUL-OCT 2026 Prof. Vignesh Muthuvijayan
Indian Institute of Technology Madras
"""
OCR_NO_NAME = """This certificate is awarded to :
for successfully completing the course .. = � q
Privacy and Security in Online Social Media
with a consolidated score of 54 %
Online Assignments | 22.63/25 | Proctored Exam | 31/75
Total number of candidates certified in this course: 16439
Prof. Kishore Kothapalli Jul-Oct 2025
IIIT Hyderabad (12 week course) IIT Madras
International Institute of Information Technology, Hyderabad
"""
OCR_SPACED_LABELS = """This certificate is awarded to
ANITA D
for successfully completing the course
User Interface Design
with a consolidated scoreof 67 %
Online Assignments 23.83/25 | Proctored Exam | 43.13/75
Prof. Kaushik Ghosh, Jan-Feb 2026 Prof. Ranjana Pathania,
Coordinator CEC (4 week course) Coordinator (NPTEL)
"""


class GeneralizedOcrTests(unittest.TestCase):
    def fields(self, text, footer=""):
        return n.parse(text, footer)

    def test_four_week_layout_has_no_header_blob_and_keeps_the_title(self):
        f = self.fields(OCR_4WEEK)
        self.assertEqual(f["course_title"], "Introduction to Quantum Computing: Quantum Algorithms and Qiskit")
        self.assertEqual(f["candidate_name"], "ASHA R K")
        self.assertEqual((f["total_marks"], f["session"], f["candidates_in_course"]), (53, "Jan-Feb 2026", 2746))

    def test_photo_debris_before_the_name_is_skipped(self):
        f = self.fields(OCR_PHOTO_DEBRIS)
        self.assertEqual(f["candidate_name"], "MEERA IYER K")
        self.assertTrue(f["course_title"].startswith("GENERATIVE"))
        self.assertLessEqual(len(f["course_title"]), 60)
        self.assertEqual(f["institution"], "Indian Institute of Technology Guwahati")

    def test_dropped_marker_lines_still_give_the_title_and_never_an_uppercase_title_as_name(self):
        f = self.fields(OCR_DROPPED_MARKERS)
        self.assertIsNone(f["candidate_name"])  # "FR" is photo debris, not a name
        self.assertEqual(f["course_title"], "THE JOY OF COMPUTING USING PYTHON")

    def test_missing_name_line_leaves_name_none_and_title_intact(self):
        f = self.fields(OCR_NO_NAME)
        self.assertIsNone(f["candidate_name"])
        self.assertEqual(f["course_title"], "Privacy and Security in Online Social Media")
        self.assertIn("Hyderabad", f["institution"] or "Hyderabad")

    def test_scoreof_without_space_and_junk_line_before_title(self):
        f = self.fields(OCR_SPACED_LABELS)
        self.assertEqual((f["total_marks"], f["course_title"], f["candidate_name"]),
                         (67, "User Interface Design", "ANITA D"))

    def test_initials_with_dots_and_multi_part_names_survive(self):
        for name in ("R. K. SHARMA", "VIDUSHA L S", "MOHAMMED ABDUL RAHMAN S", "A. P. J. ABDUL KALAM"):
            text = "This certificate is awarded to\n%s\nfor successfully completing the course\nSoft Skills\nwith a consolidated score of 81 %%" % name
            self.assertEqual(self.fields(text)["candidate_name"], name, name)

    def test_title_on_the_completing_line_and_no_boilerplate_blob(self):
        text = ("NPTEL ONLINE CERTIFICATION (Funded by the MoE, Govt. of India) Skill India\n"
                "This certificate is awarded to ASHA RAO\n"
                "for successfully completing the course Soft Skills\n"
                "with a consolidated score of 81 %")
        f = self.fields(text)
        self.assertEqual((f["candidate_name"], f["course_title"]), ("ASHA RAO", "Soft Skills"))

    def test_unanchored_header_text_is_never_returned_as_a_title(self):
        text = ("hyd gSZE NPTEL ONLINE CERTIFICATION a\n(Funded by the MoE, Govt. of India) Skill India\n"
                "Online Assignments | 15.92/25 | Proctored Exam | 36.65/75\n"
                "Total number of candidates certified in this course: 2746\nIIT Madras (4 week course)")
        f = self.fields(text)
        self.assertIsNone(f["course_title"])
        self.assertIsNone(f["candidate_name"])

    def test_multi_cohort_roll_numbers_and_sessions(self):
        for week, sess, roll in (("4", "Jan-Feb 2026", "NPTEL26CS89S455301845"),
                                 ("8", "Jul-Sep 2025", "NPTEL25ME14S123456789"),
                                 ("12", "Jul-Oct 2025", "NPTEL25HS159S458604129"),
                                 ("12", "Jan-Apr 2026", "NPTEL26EE131S472302258")):
            text = ("This certificate is awarded to\nTEST PERSON\nfor successfully completing the course\n"
                    "Some Course Title\nwith a consolidated score of 70 %%\n"
                    "Online Assignments 20/25 Proctored Exam 50/75\n%s (%s week course)" % (sess, week))
            f = self.fields(text, "Roll No: " + roll)
            self.assertEqual((f["roll_no"], f["session"], f["session_valid"]), (roll, sess, True), sess)


class TitleAndNameComparisonTests(unittest.TestCase):
    PORTAL_TITLE = "Introduction to Quantum Computing: Quantum Algorithms and Qiskit"

    def test_title_formatting_wrapping_and_ocr_drift_still_match(self):
        for up in ("Introduction to Quantum Computing Quantum Algorithms and Qiskit",
                   "INTRODUCTION TO QUANTUM COMPUTING: QUANTUM ALGORITHMS AND QISKIT",
                   "Introduction to Quantum Computing: Quantum Algorithns and Qiskit",
                   "Introduction to Quantum Computing: Quantum Algorithms and Qiskit 2",
                   "Introduction to Quantum Computing: Quantum Algorithms and Qiskit Wok"):
            self.assertTrue(n.title_match(up, self.PORTAL_TITLE), up)
        self.assertTrue(n.title_match("GENERATIVE Al FOR COMPUTER VISION", "Generative AI for Computer Vision"))
        self.assertTrue(n.title_match("Data Structures & Algorithms", "Data Structures and Algorithms"))

    def test_wider_ocr_box_with_boilerplate_still_matches(self):
        wide = "for successfully completing the course " + self.PORTAL_TITLE
        self.assertTrue(n.title_match(wide, self.PORTAL_TITLE))

    def test_genuinely_different_courses_are_rejected(self):
        for other in ("Data Structures", "Introduction to Classical Computing: Classical Algorithms and Python",
                      "Quantum Computing"):
            self.assertFalse(n.title_match(other, self.PORTAL_TITLE), other)
        self.assertFalse(n.title_match("Data Structures", "Data Structures and Algorithms"))
        self.assertFalse(n.title_match("Data Structures Advanced Topics", "Data Structures"))

    def test_paragraph_blob_is_not_comparable_and_is_flagged(self):
        blob = ("hyd NPTEL ONLINE CERTIFICATION (Funded by the MoE, Govt. of India) Skill India "
                "This certificate is awarded to for successfully completing the course " + self.PORTAL_TITLE)
        self.assertTrue(n.looks_noisy_title(blob))
        self.assertIsNone(n.title_match(blob, self.PORTAL_TITLE))
        cmp = n.compare_with_portal({"course_title": blob}, {"course_title": self.PORTAL_TITLE})
        self.assertIsNone(cmp["checks"]["course_title_match"])
        self.assertIn("course_title_ocr_noisy", cmp["notes"])
        self.assertFalse(cmp["any_mismatch"])

    def test_name_spacing_and_initials(self):
        self.assertEqual(n.name_match("VIDUSHA L S", "VIDUSHA LS"), (True, False))
        self.assertEqual(n.name_match("R. K. SHARMA", "R K SHARMA"), (True, False))
        self.assertEqual(n.name_match("VIDUSHA L S", "VIDUSHA L S"), (True, False))
        self.assertEqual(n.name_match(None, "X Y"), (None, False))

    def test_tail_noise_is_flagged_only_when_roll_and_score_agree(self):
        portal = {"roll_no": "NPTEL26CS89S455301845", "total_marks": 53, "candidate_name": "VIDUSHA L S"}
        up = dict(portal, candidate_name="VIDUSHA L S LF")
        cmp = n.compare_with_portal(up, portal)
        self.assertTrue(cmp["checks"]["candidate_name_match"])
        self.assertIn("candidate_name_ocr_noise", cmp["notes"])
        cmp = n.compare_with_portal(dict(up, total_marks=60), portal)
        self.assertFalse(cmp["checks"]["candidate_name_match"])
        self.assertIn("total_marks_match", cmp["core_mismatch"])
        self.assertIn("candidate_name_match", cmp["core_mismatch"])

    def test_real_name_swaps_are_rejected(self):
        for other in ("VIDUSHA L K", "ARJUN MEHTA", "SHARMA VIDUSHA L S ANAND", "VISHAKHA L S"):
            self.assertFalse(n.name_match(other, "VIDUSHA L S")[0], other)


class DomainTests(unittest.TestCase):
    def test_only_nptel_hosts_are_authentic(self):
        for url in ("https://nptel.ac.in/x", "https://internalapp.nptel.ac.in/x"):
            self.assertTrue(qr(url)["domain_authenticity"], url)
        for url in ("https://nptel.ac.in.evil.example/x", "https://nptel.ac.in@evil.example/x",
                    "https://evilnptel.ac.in/x", "https://verification.tn.gov.in/x",
                    "https://example.ac.in/x"):
            self.assertFalse(qr(url)["domain_authenticity"], url)

    def test_default_engine_is_unchanged(self):
        self.assertTrue(QREngine().verify_domain("https://verification.tn.gov.in/x")["domain_authenticity"])
        self.assertFalse(QREngine().verify_domain(GOOD_URL)["domain_authenticity"])


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.fields = n.parse(PAGE, FOOTER)
        self.checks = n.check_fields(self.fields, GOOD_URL)
        self.none = {"attempted": False, "matched": False}

    def run_decide(self, q=None, fields=None, checks=None, official=None, nptel=True):
        return decide(q or qr(), fields or self.fields, checks or self.checks,
                      official or self.none, nptel)

    def test_never_genuine_without_the_portal(self):
        self.assertEqual(self.run_decide()[0], "UNVERIFIED")

    def test_portal_match_is_genuine_only_with_https_authentic_qr_and_clean_checks(self):
        ok = {"attempted": True, "matched": True}
        self.assertEqual(self.run_decide(official=ok)[0], "GENUINE")
        self.assertEqual(self.run_decide(q=qr(GOOD_URL.replace("https", "http")), official=ok)[0], "SUSPICIOUS")
        bad = dict(self.checks, score_adds_up=False)
        self.assertEqual(self.run_decide(checks=bad, official=ok)[0], "SUSPICIOUS")

    def test_lookalike_qr_is_fake(self):
        self.assertEqual(self.run_decide(q=qr("https://nptel.ac.in.evil.example/x"))[0], "FAKE")

    def test_qr_for_another_roll_is_fake(self):
        other = "https://nptel.ac.in/noc/E_Certificate/NPTEL25CS117S57110008510972293"
        checks = n.check_fields(self.fields, other)
        self.assertEqual(self.run_decide(q=qr(other), checks=checks)[0], "FAKE")

    def test_unreadable_roll_lowers_confidence(self):
        fields = dict(self.fields, roll_no=None)
        verdict, confidence, _, _ = self.run_decide(fields=fields, checks=n.check_fields(fields, GOOD_URL))
        self.assertEqual((verdict, confidence), ("UNVERIFIED", 55))

    def test_missing_qr_is_suspicious_not_fake(self):
        none_qr = {"status": "NOT_FOUND", "data": None, "domain_authenticity": False, "is_secure": False}
        verdict = self.run_decide(q=none_qr, checks=n.check_fields(self.fields, None))[0]
        self.assertEqual(verdict, "SUSPICIOUS")

    def test_inconsistent_fields_and_non_nptel_documents(self):
        bad = dict(self.checks, roll_matches_session_year=False)
        self.assertEqual(self.run_decide(checks=bad)[0], "SUSPICIOUS")
        self.assertEqual(self.run_decide(nptel=False)[0], "SUSPICIOUS")


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = NPTELVerificationService()

    def run_verify(self, qr_result, fields, official_env=None):
        upload = SimpleNamespace(filename="c.jpg")
        img = np.full((100, 100, 3), 255, np.uint8)

        async def load(_file):
            return img, False

        fields = dict(fields, raw_text="x", _looks_like_nptel=True)
        env = {"NPTEL_OFFICIAL_LOOKUP": "yes"} if official_env else {}
        with patch.object(self.service, "load_document", load), \
                patch.object(self.service, "preprocess_document", lambda i, p: i), \
                patch.object(self.service, "extract_qr", lambda i: qr_result), \
                patch.object(self.service, "read_fields", lambda i: dict(fields)), \
                patch.dict(os.environ, env):
            return asyncio.get_event_loop().run_until_complete(self.service.verify(upload))

    def test_response_matches_the_shared_shape(self):
        res = self.run_verify(qr(), n.parse(PAGE, FOOTER))
        for key in ("final_decision", "confidence_score", "extracted_metadata", "display_metadata",
                    "qr_verification", "official_verification", "ml_verification",
                    "decision_reason", "decision_explanation", "decision_details"):
            self.assertIn(key, res)
        self.assertEqual(res["final_decision"], "UNVERIFIED")
        self.assertEqual(res["official_verification"]["status"], "UNAVAILABLE")
        self.assertIsNone(res["tamper_probability"])
        self.assertNotIn("raw_text", res["extracted_metadata"])
        self.assertEqual(res["display_metadata"]["roll_no"], "NPTEL25HS159S458604129")

    PORTAL = dict(n.parse(PAGE, FOOTER))

    def run_with_portal(self, portal=None, url=GOOD_URL, download=None, uploaded=None):
        """Full verify() with the portal download/parse stubbed."""
        data = download if download is not None else (b"%PDF-1.4 fake", "")
        with patch.object(self.service, "_download_pdf", return_value=data) as dl, \
                patch.object(self.service, "_portal_fields",
                             return_value=(portal, "pdf_text") if portal else (None, "unavailable")):
            res = self.run_verify(qr(url), uploaded or n.parse(PAGE, FOOTER), official_env=True)
        return res, dl

    def test_matching_portal_pdf_is_genuine_and_fills_official_fields(self):
        res, _ = self.run_with_portal(dict(self.PORTAL))
        self.assertEqual(res["final_decision"], "GENUINE")
        self.assertEqual(res["official_verification"]["status"], "MATCHED")
        self.assertEqual(res["official_verification"]["score"], 100)
        self.assertTrue(all(v is True for v in res["official_verification"]["checks"].values()))
        comp = res["nptel_verification"]["official_comparison"]
        self.assertEqual((comp["source"], comp["score"]), ("pdf_text", 100))
        self.assertEqual(res["display_metadata"]["source"], "official_record")

    def test_one_core_mismatch_is_suspicious_and_roll_mismatch_is_fake(self):
        res, _ = self.run_with_portal(dict(self.PORTAL, total_marks=60))
        self.assertEqual(res["final_decision"], "SUSPICIOUS")
        self.assertFalse(res["official_verification"]["checks"]["total_marks_match"])
        res, _ = self.run_with_portal(dict(self.PORTAL, roll_no="NPTEL25HS159S111111111"))
        self.assertEqual(res["final_decision"], "FAKE")
        res, _ = self.run_with_portal(dict(self.PORTAL, candidate_name="SOMEONE ELSE", total_marks=60))
        self.assertEqual(res["final_decision"], "FAKE")

    def test_unreadable_uploaded_field_cannot_reach_genuine(self):
        uploaded = dict(n.parse(PAGE, FOOTER), candidate_name=None)
        res, _ = self.run_with_portal(dict(self.PORTAL), uploaded=uploaded)
        self.assertEqual(res["final_decision"], "UNVERIFIED")

    def test_noc_style_qr_url_matches_the_footer_roll(self):
        uploaded = dict(n.parse(PAGE, FOOTER), roll_no="NPTEL26CS89S455301845", session_year=2026)
        url = "https://nptel.ac.in/noc/E_Certificate/NOC26CS89S45530184503226620"
        res, _ = self.run_with_portal(dict(uploaded), url=url, uploaded=uploaded)
        self.assertTrue(res["nptel_verification"]["checks"]["qr_matches_roll"])
        self.assertEqual(res["final_decision"], "GENUINE")

    def test_portal_failures_leave_the_verdict_unverified(self):
        for reason in ("Portal answered HTTP 404.", "Portal unreachable (ReadTimeout).",
                       "Portal did not return a PDF (inconclusive)."):
            with self.subTest(reason=reason):
                res, _ = self.run_with_portal(download=(None, reason))
                self.assertEqual(res["final_decision"], "UNVERIFIED")
                self.assertEqual(res["official_verification"]["status"], "UNAVAILABLE")
                self.assertEqual(res["nptel_verification"]["official_comparison"]["source"], "unavailable")
                self.assertEqual(res["official_verification"]["error"], reason)

    def test_unreadable_pdf_is_unavailable(self):
        res, _ = self.run_with_portal(portal=None)
        self.assertEqual(res["final_decision"], "UNVERIFIED")

    def test_lookup_is_off_by_default(self):
        with patch.object(nptel_service.requests, "get") as get:
            res = self.run_verify(qr(), n.parse(PAGE, FOOTER))
        get.assert_not_called()
        self.assertEqual(res["final_decision"], "UNVERIFIED")

    def test_unsafe_qr_links_are_blocked_without_any_request(self):
        with patch.object(nptel_service.requests, "get") as get:
            res = self.run_verify(qr("https://nptel.ac.in.evil.example/x"), n.parse(PAGE, FOOTER),
                                  official_env=True)
            self.assertEqual(res["nptel_verification"]["official_comparison"]["source"], "blocked")
            res = self.run_verify(qr("http://nptel.ac.in/noc/E_Certificate/X"), n.parse(PAGE, FOOTER),
                                  official_env=True)
            self.assertEqual(res["nptel_verification"]["official_comparison"]["source"], "blocked")
        get.assert_not_called()


class FakeResponse:
    def __init__(self, status=200, body=b"%PDF-1.4 x", headers=None, chunk=65536):
        self.status_code, self.headers = status, headers or {}
        self._body, self._chunk = body, chunk

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def iter_content(self, size):
        for i in range(0, len(self._body), self._chunk):
            yield self._body[i:i + self._chunk]


class DownloadGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = NPTELVerificationService()

    def download(self, response=None, error=None):
        with patch.object(nptel_service.requests, "get",
                          side_effect=error, return_value=response) as get:
            out = self.service._download_pdf(GOOD_URL)
        return out, get

    def test_request_is_hardened(self):
        (data, _), get = self.download(FakeResponse())
        self.assertEqual(data, b"%PDF-1.4 x")
        kw = get.call_args.kwargs
        self.assertFalse(kw["allow_redirects"])
        self.assertTrue(kw["stream"])
        self.assertEqual(kw["timeout"], (3, 8))

    def test_redirect_and_error_statuses_are_rejected(self):
        for status in (301, 302, 404, 500):
            (data, reason), _ = self.download(FakeResponse(status))
            self.assertIsNone(data, status)
            self.assertIn(str(status), reason)

    def test_declared_and_streamed_oversize_are_rejected(self):
        big = nptel_service._MAX_PORTAL_BYTES
        (data, reason), _ = self.download(FakeResponse(headers={"Content-Length": str(big + 1)}))
        self.assertIsNone(data)
        self.assertIn("too large", reason)
        body = b"%PDF" + b"0" * (big + 10)  # no Content-Length header
        (data, reason), _ = self.download(FakeResponse(body=body, chunk=1 << 20))
        self.assertIsNone(data)
        self.assertIn("too large", reason)

    def test_html_and_timeouts_are_inconclusive(self):
        (data, reason), _ = self.download(FakeResponse(body=b"<html>captcha</html>"))
        self.assertIsNone(data)
        self.assertIn("not return a PDF", reason)
        (data, reason), _ = self.download(error=nptel_service.requests.ReadTimeout("slow"))
        self.assertIsNone(data)
        self.assertIn("ReadTimeout", reason)

    def two_step(self, html_body, second=None):
        responses = [FakeResponse(body=html_body)]
        if second is not None:
            responses.append(second)
        with patch.object(nptel_service.requests, "get", side_effect=responses) as get:
            out = self.service._download_pdf(GOOD_URL)
        return out, get

    @staticmethod
    def wrapper(src):
        return ('<!DOCTYPE html><html><body><iframe width="100%%" src="%s"></iframe></body></html>' % src).encode()

    def test_html_wrapper_with_archive_iframe_returns_the_pdf(self):
        url = "https://archive.nptel.ac.in/noc/Ecertificate/?q=NOC26CS89S455301845"
        (data, reason), get = self.two_step(self.wrapper(url), FakeResponse(body=b"%PDF-1.7 real"))
        self.assertEqual((data, reason), (b"%PDF-1.7 real", ""))
        self.assertEqual(get.call_count, 2)
        for call in get.call_args_list:
            self.assertFalse(call.kwargs["allow_redirects"])
            self.assertEqual(call.kwargs["timeout"], (3, 8))
        self.assertEqual(get.call_args_list[1].args[0], url)

    def test_relative_and_entity_encoded_iframe_src_resolve_on_the_portal(self):
        body = self.wrapper("/noc/E?a=1&amp;b=2")
        (data, _), get = self.two_step(body, FakeResponse(body=b"%PDF-1"))
        self.assertEqual(data, b"%PDF-1")
        self.assertEqual(get.call_args_list[1].args[0], "https://nptel.ac.in/noc/E?a=1&b=2")

    def test_unsafe_iframe_targets_are_not_fetched(self):
        for src in ("https://evil.example/x.pdf", "http://archive.nptel.ac.in/x.pdf",
                    "https://archive.nptel.ac.in.evil.example/x", "https://nptel.ac.in@evil.example/x",
                    "https://archive.nptel.ac.in:8443/x", "//evil.example/x", "javascript:alert(1)"):
            with self.subTest(src=src):
                (data, reason), get = self.two_step(self.wrapper(src))
                self.assertIsNone(data)
                self.assertIn("outside NPTEL", reason)
                self.assertEqual(get.call_count, 1)  # no second request

    def test_chained_html_and_multiple_or_missing_frames_are_inconclusive(self):
        good = "https://archive.nptel.ac.in/a"
        (data, reason), get = self.two_step(self.wrapper(good),
                                            FakeResponse(body=self.wrapper("https://archive.nptel.ac.in/b")))
        self.assertIsNone(data)
        self.assertIn("did not return a PDF", reason)
        self.assertEqual(get.call_count, 2)  # never a third fetch
        two = b"<html><iframe src='https://archive.nptel.ac.in/a'></iframe><iframe src='https://archive.nptel.ac.in/b'></iframe></html>"
        (data, _), get = self.two_step(two)
        self.assertIsNone(data)
        self.assertEqual(get.call_count, 1)
        (data, _), get = self.two_step(b"<html><body>captcha</body></html>")
        self.assertIsNone(data)
        self.assertEqual(get.call_count, 1)

    def test_iframe_fetch_obeys_the_size_cap_and_status(self):
        url = "https://archive.nptel.ac.in/a"
        big = nptel_service._MAX_PORTAL_BYTES
        (data, reason), _ = self.two_step(self.wrapper(url),
                                          FakeResponse(headers={"Content-Length": str(big + 1)}))
        self.assertIn("too large", reason)
        (data, reason), _ = self.two_step(self.wrapper(url), FakeResponse(status=302))
        self.assertIn("302", reason)

    ARCHIVE = "https://archive.nptel.ac.in/certificate.php?q=NOC26CS89S45530184503226620"
    GCS = ("https://storage.googleapis.com/2026-mar-halltickets/certificate-generation-mar26/"
           "NOC26CS89S45530184503226620.pdf?X-Goog-Algorithm=GOOG4-RSA-SHA256&X-Goog-Signature=abc")

    def redirect_chain(self, location, third=None, status=302):
        """wrapper -> archive 302 -> (third). Returns (result, get mock)."""
        responses = [FakeResponse(body=self.wrapper(self.ARCHIVE)),
                     FakeResponse(status=status, headers={"Location": location})]
        if third is not None:
            responses.append(third)
        with patch.object(nptel_service.requests, "get", side_effect=responses) as get:
            out = self.service._download_pdf(GOOD_URL)
        return out, get

    def test_archive_302_to_signed_gcs_pdf_is_followed_once(self):
        for status in (301, 302, 307, 308):
            with self.subTest(status=status):
                (data, reason), get = self.redirect_chain(self.GCS, FakeResponse(body=b"%PDF-1.7 cert"), status)
                self.assertEqual((data, reason), (b"%PDF-1.7 cert", ""))
                self.assertEqual(get.call_count, 3)
                for call in get.call_args_list:
                    self.assertFalse(call.kwargs["allow_redirects"])
                    self.assertEqual(call.kwargs["timeout"], (3, 8))
                self.assertEqual(get.call_args_list[2].args[0], self.GCS)

    def test_unsafe_redirect_targets_are_never_fetched(self):
        base = "https://storage.googleapis.com/2026-mar-halltickets/certificate-generation-mar26/"
        cid = "NOC26CS89S45530184503226620"
        bad = ("https://evil.example/2026-mar-halltickets/certificate-generation-mar26/%s.pdf" % cid,
               "http://storage.googleapis.com/2026-mar-halltickets/certificate-generation-mar26/%s.pdf" % cid,
               "https://storage.googleapis.com.evil.example/2026-mar-halltickets/certificate-generation-mar26/%s.pdf" % cid,
               "https://evil.storage.googleapis.com/2026-mar-halltickets/certificate-generation-mar26/%s.pdf" % cid,
               "https://user@storage.googleapis.com/2026-mar-halltickets/certificate-generation-mar26/%s.pdf" % cid,
               "https://storage.googleapis.com:8443/2026-mar-halltickets/certificate-generation-mar26/%s.pdf" % cid,
               base + cid + ".html",
               base + cid,
               "https://storage.googleapis.com/other-bucket/%s.pdf" % cid,
               base + "NOC26CS89S99999999999.pdf",  # a different certificate
               "")  # a relative Location resolves inside the portal and is covered by the legacy-chain tests
        for location in bad:
            with self.subTest(location=location):
                (data, reason), get = self.redirect_chain(location)
                self.assertIsNone(data)
                self.assertIn("not allowed", reason)
                self.assertEqual(get.call_count, 2)  # wrapper + archive only

    def test_chained_redirects_and_non_pdf_after_redirect_are_rejected(self):
        (data, reason), get = self.redirect_chain(
            self.GCS, FakeResponse(status=302, headers={"Location": "https://storage.googleapis.com/x.pdf"}))
        self.assertIsNone(data)
        self.assertIn("more than once", reason)
        self.assertEqual(get.call_count, 3)  # the second redirect is not fetched
        (data, reason), _ = self.redirect_chain(self.GCS, FakeResponse(body=b"<html>denied</html>"))
        self.assertIsNone(data)
        (data, reason), _ = self.redirect_chain(self.GCS, FakeResponse(status=403))
        self.assertIn("403", reason)

    def test_redirects_are_not_followed_on_the_first_fetch_or_gcs_hop(self):
        with patch.object(nptel_service.requests, "get",
                          side_effect=[FakeResponse(status=302, headers={"Location": self.GCS})]) as get:
            data, reason = self.service._download_pdf(GOOD_URL)
        self.assertIsNone(data)
        self.assertIn("302", reason)
        self.assertEqual(get.call_count, 1)

    def test_service_account_signed_url_is_accepted_without_the_folder(self):
        ok = self.service.gcs_pdf_redirect_is_safe
        signed = ("https://storage.googleapis.com/some-other-folder/NOC26CS89S45530184503226620.pdf"
                  "?X-Goog-Credential=nptel-exam.iam.gserviceaccount.com%2F20260301%2Fauto%2Fstorage")
        self.assertTrue(ok(signed, self.ARCHIVE))
        self.assertFalse(ok(signed.replace("nptel-exam", "other"), self.ARCHIVE))
        # no id in the requested link: the id check is skipped
        self.assertTrue(ok(self.GCS, "https://archive.nptel.ac.in/certificate.php"))

    def test_portal_url_allowlist(self):
        ok = self.service.portal_url_is_safe
        for url in (GOOD_URL, "https://internalapp.nptel.ac.in/x", "https://nptel.ac.in:443/x",
                    "https://archive.nptel.ac.in/noc/Ecertificate/?q=1",
                    "https://files.archive.nptel.ac.in/x.pdf"):
            self.assertTrue(ok(url), url)
        for url in ("http://nptel.ac.in/x", "https://nptel.ac.in.evil.example/x",
                    "https://nptel.ac.in@evil.example/x", "https://evilnptel.ac.in/x",
                    "https://nptel.ac.in:8443/x", "ftp://nptel.ac.in/x", "", None,
                    "http://archive.nptel.ac.in/x", "https://archive.nptel.ac.in.evil.example/x",
                    "https://archive.nptel.ac.in@evil.example/x", "https://xarchive.nptel.ac.in.com/x",
                    "https://archive-nptel.ac.in/x"):
            self.assertFalse(ok(url), url)


class PortalPdfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = NPTELVerificationService()

    @staticmethod
    def make_pdf(text):
        import fitz
        doc = fitz.open()
        page = doc.new_page()
        if text:
            page.insert_text((40, 60), text, fontsize=9)
        return doc.tobytes()

    def test_text_layer_is_used_when_selectable(self):
        try:
            pdf = self.make_pdf(PAGE.replace("\n", "  \n") + FOOTER + "\n" + "pad " * 30)
        except ImportError:
            self.skipTest("PyMuPDF not installed")
        fields, source = self.service._portal_fields(pdf)
        self.assertEqual(source, "pdf_text")
        self.assertEqual(fields["roll_no"], "NPTEL25HS159S458604129")

    def test_flattened_pdf_falls_back_to_rendering_and_ocr(self):
        try:
            pdf = self.make_pdf("")
        except ImportError:
            self.skipTest("PyMuPDF not installed")
        page = np.full((50, 50, 3), 255, np.uint8)
        with patch("pdf2image.convert_from_bytes", return_value=[page]), \
                patch.object(self.service, "read_fields",
                             return_value=dict(n.parse(PAGE, FOOTER), raw_text="x", _looks_like_nptel=True)):
            fields, source = self.service._portal_fields(pdf)
        self.assertEqual(source, "pdf_ocr")
        self.assertEqual(fields["candidate_name"], "VANI SHUKLA")
        self.assertNotIn("raw_text", fields)

    def test_garbage_bytes_are_unavailable(self):
        with patch("pdf2image.convert_from_bytes", side_effect=RuntimeError("bad")):
            self.assertEqual(self.service._portal_fields(b"%PDF-garbage"), (None, "unavailable"))


class ComparatorTests(unittest.TestCase):
    def test_identical_and_noisy_matches(self):
        up, portal = n.parse(PAGE, FOOTER), n.parse(PAGE, FOOTER)
        cmp = n.compare_with_portal(up, portal)
        self.assertEqual((cmp["score"], cmp["core_match"], cmp["any_mismatch"]), (100, True, False))
        noisy = dict(up, candidate_name="VANI SHUKLA F", course_title="Soft Skils")
        self.assertTrue(n.compare_with_portal(noisy, portal)["checks"]["candidate_name_match"])
        self.assertTrue(n.compare_with_portal(noisy, portal)["checks"]["course_title_match"])

    def test_each_mismatch_is_detected(self):
        up, portal = n.parse(PAGE, FOOTER), n.parse(PAGE, FOOTER)
        for field, bad, check in (("candidate_name", "RAHUL KUMAR", "candidate_name_match"),
                                  ("course_title", "Data Structures", "course_title_match"),
                                  ("total_marks", 93, "total_marks_match"),
                                  ("roll_no", "NPTEL25CS999S123456789", "roll_no_match"),
                                  ("institution", "Indian Institute of Technology Madras", "institution_match")):
            cmp = n.compare_with_portal(dict(up, **{field: bad}), portal)
            self.assertFalse(cmp["checks"][check], field)
            self.assertLess(cmp["score"], 100)

    def test_missing_fields_are_not_counted_as_mismatches(self):
        up = dict(n.parse(PAGE, FOOTER), course_title=None, institution=None)
        cmp = n.compare_with_portal(up, n.parse(PAGE, FOOTER))
        self.assertIsNone(cmp["checks"]["course_title_match"])
        self.assertEqual(cmp["score"], 100)
        self.assertTrue(cmp["core_match"])
        self.assertFalse(cmp["any_mismatch"])


class RouteTests(unittest.TestCase):
    def test_route_needs_auth_and_records_history(self):
        client = TestClient(app)
        self.assertEqual(client.post("/api/academic/nptel").status_code, 401)
        app.dependency_overrides[require_user] = lambda: CurrentUser("u1", "a@example.test", "user")
        self.addCleanup(app.dependency_overrides.clear)
        result = {"final_decision": "UNVERIFIED"}

        async def fake(_file):
            return result

        with patch.object(academic.nptel_service, "verify", fake), \
                patch.object(academic, "record_verification") as rec:
            response = client.post("/api/academic/nptel", files={"file": ("c.jpg", b"x", "image/jpeg")})
        self.assertEqual(response.json(), result)
        self.assertEqual(rec.call_args.args[1:3], ("nptel", "c.jpg"))

    def test_history_accepts_the_nptel_type(self):
        from app.core import history
        self.assertIn("nptel", history.DOC_TYPES)


def fake_certs(folder, count, twins=()):
    rng = np.random.RandomState(1)
    for i in range(count):
        img = rng.randint(0, 255, (160, 220, 3)).astype(np.uint8)
        cv2.imwrite(os.path.join(folder, "NPC_%d.jpg" % i), img)
    for i in twins:  # same picture re-saved under another name
        img = cv2.imread(os.path.join(folder, "NPC_%d.jpg" % i))
        cv2.imwrite(os.path.join(folder, "NPC_%d_copy.png" % i), img)


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.inp, self.out = os.path.join(self.tmp, "in"), os.path.join(self.tmp, "out")
        os.makedirs(self.inp)
        fake_certs(self.inp, 24, twins=(0, 5))
        self.before = sorted(os.listdir(self.inp))
        self.summary = gen.generate(self.inp, self.out, seed=3, genuine_aug=2, tampered_per_cert=4)
        with open(os.path.join(self.out, "manifest.csv"), encoding="utf-8") as fh:
            self.rows = list(csv.DictReader(fh))

    def test_input_folder_is_untouched(self):
        self.assertEqual(sorted(os.listdir(self.inp)), self.before)

    def test_no_group_or_cert_crosses_splits(self):
        for key in ("group_id", "cert_id"):
            seen = {}
            for r in self.rows:
                seen.setdefault(r[key], set()).add(r["split"])
            self.assertTrue(all(len(v) == 1 for v in seen.values()), key)

    def test_twins_share_a_group(self):
        groups = {r["cert_id"]: r["group_id"] for r in self.rows}
        self.assertEqual(groups["NPC_0"], groups["NPC_0_copy"])
        self.assertEqual(groups["NPC_5"], groups["NPC_5_copy"])
        self.assertEqual(self.summary["certificates"], 26)
        self.assertEqual(self.summary["groups"], 24)

    def test_all_splits_populated_with_both_classes(self):
        for split in gen.SPLITS:
            labels = {r["label"] for r in self.rows if r["split"] == split}
            self.assertEqual(labels, {"genuine", "tampered"}, split)

    def test_donors_come_from_the_same_split(self):
        split_of = {r["cert_id"]: r["split"] for r in self.rows}
        for r in self.rows:
            if r["label"] == "tampered":
                self.assertEqual(split_of[r["donor_cert_id"]], r["split"])

    def test_every_compression_profile_is_used_by_both_classes(self):
        for label in ("genuine", "tampered"):
            used = {r["compression"] for r in self.rows if r["label"] == label}
            self.assertEqual(used, {c[0] for c in gen.COMPRESSION}, label)

    def test_all_tamper_types_present_and_files_written(self):
        self.assertEqual({r["tamper_type"] for r in self.rows if r["label"] == "tampered"},
                         set(gen.TAMPER_TYPES))
        for r in self.rows[:20]:
            self.assertTrue(os.path.isfile(os.path.join(self.out, r["path"])))

    def test_default_settings_also_produce_every_tamper_type(self):
        out = os.path.join(self.tmp, "out_default")
        gen.generate(self.inp, out, seed=3)  # defaults: 3 tampered per certificate
        with open(os.path.join(out, "manifest.csv"), encoding="utf-8") as fh:
            kinds = {r["tamper_type"] for r in csv.DictReader(fh) if r["label"] == "tampered"}
        self.assertEqual(kinds, set(gen.TAMPER_TYPES))

    def test_output_inside_input_or_repo_is_refused(self):
        with self.assertRaises(SystemExit):
            gen.generate(self.inp, os.path.join(self.inp, "sub"))
        repo_dir = os.path.join(os.path.dirname(gen.__file__), "..", "tmp_out")
        with self.assertRaises(SystemExit):
            gen.generate(self.inp, repo_dir)

    def test_split_is_deterministic(self):
        a = gen.assign_splits(["g%d" % i for i in range(30)], seed=1)
        self.assertEqual(a, gen.assign_splits(["g%d" % i for i in range(30)], seed=1))
        counts = [list(a.values()).count(s) for s in gen.SPLITS]
        self.assertEqual(counts, [24, 3, 3])

    def test_genuine_augmentation_never_flips(self):
        import random
        img = np.zeros((60, 80, 3), np.uint8)
        img[:, :20] = 255  # bright left strip
        for seed in range(30):
            out, _ = gen.augment_genuine(img, random.Random(seed))
            self.assertGreater(out[:, :40].mean(), out[:, 40:].mean())


class NoisyOcrDecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = NPTELVerificationService()

    run_verify = ServiceTests.run_verify
    run_with_portal = ServiceTests.run_with_portal

    PORTAL = dict(n.parse(BARE_PDF, BARE_PDF), institution=None)
    BLOB = ("NPTEL ONLINE CERTIFICATION (Funded by the MoE, Govt. of India) Skill India This certificate "
            "is awarded to for successfully completing the course " + PORTAL["course_title"])

    URL = "https://nptel.ac.in/noc/E_Certificate/NPTEL26CS89S45530184503226620"

    def uploaded(self, **over):
        return dict(self.PORTAL, institution="Indian Institute of Technology Madras", **over)

    def test_noisy_title_with_matching_roll_and_score_is_genuine_with_a_hint(self):
        res, _ = self.run_with_portal(dict(self.PORTAL), url=self.URL, uploaded=self.uploaded(course_title=self.BLOB))
        self.assertEqual(res["final_decision"], "GENUINE")
        self.assertEqual(res["confidence_score"], 90)
        comp = res["nptel_verification"]["official_comparison"]
        self.assertIn("course_title_ocr_noisy", comp["notes"])
        self.assertIsNone(comp["checks"]["course_title_match"])
        self.assertTrue(any("sharper or tighter crop" in line for line in res["decision_explanation"]))

    def test_name_tail_noise_stays_genuine_with_a_hint_and_lower_confidence(self):
        res, _ = self.run_with_portal(dict(self.PORTAL), url=self.URL, uploaded=self.uploaded(candidate_name="VIDUSHA L S LF"))
        self.assertEqual((res["final_decision"], res["confidence_score"]), ("GENUINE", 90))
        self.assertTrue(any("candidate name" in line for line in res["decision_explanation"]))

    def test_tail_noise_with_a_score_mismatch_is_not_forgiven(self):
        res, _ = self.run_with_portal(dict(self.PORTAL), url=self.URL,
                                      uploaded=self.uploaded(candidate_name="VIDUSHA L S LF", total_marks=60))
        self.assertEqual(res["final_decision"], "FAKE")

    def test_a_clean_but_different_title_is_suspicious_not_genuine(self):
        res, _ = self.run_with_portal(dict(self.PORTAL), url=self.URL, uploaded=self.uploaded(course_title="Data Structures"))
        self.assertEqual(res["final_decision"], "SUSPICIOUS")
        self.assertFalse(res["official_verification"]["checks"]["course_title_match"])

    def test_unreadable_name_is_unverified_with_the_right_reason(self):
        res, _ = self.run_with_portal(dict(self.PORTAL), url=self.URL, uploaded=self.uploaded(candidate_name=None))
        self.assertEqual((res["final_decision"], res["confidence_score"]), ("UNVERIFIED", 65))
        self.assertIn("could not be read", res["decision_reason"])

    def test_portal_roll_or_score_mismatch_is_never_softened_by_noise(self):
        res, _ = self.run_with_portal(dict(self.PORTAL), url=self.URL, uploaded=self.uploaded(roll_no="NPTEL26CS89S999999999",
                                                                               course_title=self.BLOB))
        self.assertEqual(res["final_decision"], "FAKE")

OCR_NAME_LINE_LOST = """oy ~=
<<} NPTEL ONLINE CERTIFICATION oe
NE J = (Funded by the MoE, Govt. of India) Skill India
This certificate is awarded to :
A . IS for successfully completing the course So) 4
Education for Sustainable Development :
with a consolidated score of 76 %
Online Assignments | 25/25 | Proctored Exam | 51/75
Total number of candidates certified in this course: 21132
Jan-Apr 2026 Prof. Haimanti Banerji
(12 week course) IT Kharagpur
"""


class AwardeeBandRetryTests(unittest.TestCase):
    """Full-page Tesseract sometimes merges columns and never emits the name line."""

    @classmethod
    def setUpClass(cls):
        cls.service = NPTELVerificationService()

    def retry(self, band_text, portal_name="ASHA R K", words=None, calls=None):
        img = np.full((900, 1300, 3), 255, np.uint8)
        words = words if words is not None else {"awarded": (200, 30), "successfully": (330, 40)}
        crops = []

        def read_crop(gray, psm):
            crops.append((gray.shape, psm))
            return band_text

        with patch.object(self.service.ocr_engine, "locate_words", return_value=words), \
                patch.object(self.service.ocr_engine, "read_crop", side_effect=read_crop):
            out = self.service._retry_awardee_name(img, portal_name)
        if calls is not None:
            calls.extend(crops)
        return out

    def test_the_full_page_text_really_loses_the_name_but_keeps_the_rest(self):
        f = n.parse(OCR_NAME_LINE_LOST, "Roll No: NPTEL26HS58S1067500154")
        self.assertIsNone(f["candidate_name"])  # root cause: not in the OCR text at all
        self.assertEqual(f["course_title"], "Education for Sustainable Development")
        self.assertEqual((f["total_marks"], f["roll_no"]), (76, "NPTEL26HS58S1067500154"))

    def test_name_is_recovered_from_the_band_and_noise_lines_are_ignored(self):
        crops = []
        out = self.retry("we ay ee ee eer ee eee oe\n\nASHA R K\n", calls=crops)
        self.assertEqual(out, "ASHA R K")
        shape, psm = crops[0]
        self.assertEqual(psm, 11)
        self.assertLess(shape[0], 200)  # only the strip between the two anchor lines
        self.assertLess(shape[1], 1300)  # medal and photo columns are cropped out

    def test_only_a_candidate_matching_the_portal_is_accepted(self):
        for text in ("ARJUN MEHTA", "FR", "la", "EDUCATION FOR SUSTAINABLE DEVELOPMENT", "", "ASHA R K LF9X"):
            self.assertIsNone(self.retry(text), text)

    def test_noisy_tail_on_the_band_is_still_matched_by_the_comparison_rules(self):
        self.assertEqual(self.retry("ASHA R K LF"), "ASHA R K LF")

    def test_missing_anchors_fall_back_to_the_usual_band(self):
        crops = []
        self.assertEqual(self.retry("ASHA R K", words={}, calls=crops), "ASHA R K")
        self.assertGreater(crops[0][0][0], 100)

    def test_ocr_failure_returns_none(self):
        with patch.object(self.service.ocr_engine, "locate_words", side_effect=RuntimeError("boom")):
            self.assertIsNone(self.service._retry_awardee_name(np.full((100, 100, 3), 255, np.uint8), "X Y Z"))


class AwardeeRetryInVerifyTests(unittest.TestCase):
    setUpClass = classmethod(lambda cls: setattr(cls, "service", NPTELVerificationService()))
    run_verify = ServiceTests.run_verify
    run_with_portal = ServiceTests.run_with_portal
    URL = "https://nptel.ac.in/noc/E_Certificate/NPTEL26CS89S45530184503226620"

    def portal(self):
        return dict(n.parse(BARE_PDF, BARE_PDF), institution=None)

    def uploaded(self, **over):
        return dict(self.portal(), institution="Indian Institute of Technology Madras", **over)

    def test_recovered_name_completes_the_match_and_is_reported(self):
        with patch.object(self.service, "_retry_awardee_name", return_value="VIDUSHA L S") as retry:
            res, _ = self.run_with_portal(self.portal(), url=self.URL, uploaded=self.uploaded(candidate_name=None))
        retry.assert_called_once()
        self.assertEqual(retry.call_args.args[1], "VIDUSHA L S")
        self.assertEqual(res["final_decision"], "GENUINE")
        comp = res["nptel_verification"]["official_comparison"]
        self.assertEqual(comp["recovered"], ["candidate_name"])
        self.assertTrue(comp["checks"]["candidate_name_match"])
        self.assertEqual(res["extracted_metadata"]["candidate_name"], "VIDUSHA L S")
        self.assertTrue(any("re-read" in line for line in res["decision_explanation"]))

    def test_failed_retry_keeps_the_verdict_unverified(self):
        with patch.object(self.service, "_retry_awardee_name", return_value=None):
            res, _ = self.run_with_portal(self.portal(), url=self.URL, uploaded=self.uploaded(candidate_name=None))
        self.assertEqual(res["final_decision"], "UNVERIFIED")
        self.assertEqual(res["nptel_verification"]["official_comparison"]["recovered"], [])

    def test_retry_only_runs_when_the_name_is_missing_and_the_portal_has_one(self):
        with patch.object(self.service, "_retry_awardee_name") as retry:
            self.run_with_portal(self.portal(), url=self.URL, uploaded=self.uploaded())
            self.run_with_portal(dict(self.portal(), candidate_name=None), url=self.URL,
                                 uploaded=self.uploaded(candidate_name=None))
        retry.assert_not_called()

    def test_retry_cannot_rescue_a_roll_or_score_mismatch(self):
        with patch.object(self.service, "_retry_awardee_name", return_value="VIDUSHA L S"):
            res, _ = self.run_with_portal(self.portal(), url=self.URL,
                                          uploaded=self.uploaded(candidate_name=None, total_marks=60))
        self.assertEqual(res["final_decision"], "SUSPICIOUS")


if __name__ == "__main__":
    unittest.main()
