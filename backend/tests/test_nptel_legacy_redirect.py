"""Legacy /noc/E_Certificate/<id> chain, 6->C roll slips and the verdicts that follow."""
import logging
import unittest
from unittest.mock import patch

from app.parsers import nptel_parser as n
from app.services.nptel_service import NPTELVerificationService, decide

ID = "NPTEL25HS159S45860412910953725"
QR = "https://nptel.ac.in/noc/E_Certificate/" + ID
ARCHIVE = "https://archive.nptel.ac.in/noc/E_Certificate/" + ID
LANDING = "https://archive.nptel.ac.in/noc/Ecertificate/?q=" + ID
WRAPPER = ('<!DOCTYPE html><html><body><iframe src="%s" title="c"></iframe></body></html>' % ARCHIVE).encode()
LANDING_HTML = (b"<center><a href=../../content/noc/NOC25/SEM2/Ecertificates/109/noc25-hs159/"
                b"Course/" + ID.encode() + b".pdf target=_blank>Download</a></center>")
HTML = {"Content-Type": "text/html"}


class Resp:
    def __init__(self, status=200, body=b"", headers=None):
        self.status_code, self.headers, self._body = status, headers or {}, body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def iter_content(self, size):
        yield self._body


def redirect(location):
    return Resp(302, headers={"Location": location, "Content-Type": "text/html"})


class LegacyChainTests(unittest.TestCase):
    def setUp(self):
        self.svc = NPTELVerificationService()

    def run_chain(self, responses):
        with patch("app.services.nptel_service.requests.get", side_effect=responses) as get:
            with self.assertLogs("app.services.nptel_service", level=logging.INFO) as logs:
                result = self.svc._download_pdf(QR)
        return result, get, "\n".join(logs.output)

    def test_wrapper_iframe_302_landing_then_pdf(self):
        (pdf, reason), get, _ = self.run_chain([
            Resp(200, WRAPPER, HTML), redirect(LANDING), Resp(200, LANDING_HTML, HTML),
            Resp(200, b"%PDF-1.7 body")])
        self.assertEqual((pdf, reason), (b"%PDF-1.7 body", ""))
        urls = [c.args[0] for c in get.call_args_list]
        self.assertEqual(urls, [QR, ARCHIVE, LANDING,
                                "https://archive.nptel.ac.in/content/noc/NOC25/SEM2/Ecertificates/109/"
                                "noc25-hs159/Course/" + ID + ".pdf"])
        self.assertTrue(all(c.kwargs["allow_redirects"] is False for c in get.call_args_list))

    def test_login_wall_redirect_is_not_followed(self):
        (pdf, reason), get, logs = self.run_chain([
            Resp(200, WRAPPER, HTML), redirect("https://archive.nptel.ac.in/login?next=/x")])
        self.assertIsNone(pdf)
        self.assertEqual(get.call_count, 2)
        self.assertIn("redirect rejected", logs)
        self.assertNotIn("next=", logs)

    def test_off_portal_redirect_is_not_followed(self):
        (pdf, _), get, _ = self.run_chain([
            Resp(200, WRAPPER, HTML), redirect("https://evil.example.com/noc/Ecertificate/?q=1")])
        self.assertIsNone(pdf)
        self.assertEqual(get.call_count, 2)

    def test_landing_link_off_domain_is_not_fetched(self):
        page = b'<a href="https://evil.example.com/c.pdf">x</a>'
        (pdf, _), get, _ = self.run_chain([
            Resp(200, WRAPPER, HTML), redirect(LANDING), Resp(200, page, HTML)])
        self.assertIsNone(pdf)
        self.assertEqual(get.call_count, 3)

    def test_landing_without_link_and_non_pdf_target_are_inconclusive(self):
        (pdf, reason), get, _ = self.run_chain([
            Resp(200, WRAPPER, HTML), redirect(LANDING), Resp(200, b"<html>none</html>", HTML)])
        self.assertIsNone(pdf)
        self.assertIn("did not return a PDF", reason)
        (pdf, _), get, _ = self.run_chain([
            Resp(200, WRAPPER, HTML), redirect(LANDING), Resp(200, LANDING_HTML, HTML),
            Resp(200, b"<html>not a pdf</html>", HTML)])
        self.assertIsNone(pdf)
        self.assertEqual(get.call_count, 4)

    def test_second_redirect_on_the_pdf_link_is_rejected(self):
        (pdf, _), get, _ = self.run_chain([
            Resp(200, WRAPPER, HTML), redirect(LANDING), Resp(200, LANDING_HTML, HTML),
            redirect("https://archive.nptel.ac.in/elsewhere.pdf")])
        self.assertIsNone(pdf)
        self.assertEqual(get.call_count, 4)


class RollSlipTests(unittest.TestCase):
    PORTAL_ROLL = "NPTEL26CS89S455301845"

    def test_six_for_c_with_cw_prefix_parses_and_keeps_raw(self):
        roll, raw = n.extract_roll_with_raw("Roll No: CWNPTEL266S89S455301845")
        self.assertEqual(roll, self.PORTAL_ROLL)
        self.assertEqual(raw, "NPTEL266S89S455301845")

    def test_normal_rolls_unchanged(self):
        self.assertEqual(n.normalize_roll("NPTEL26CS89S455301845"), self.PORTAL_ROLL)
        self.assertEqual(n.normalize_roll("NOC26CS89S455301845"), self.PORTAL_ROLL)

    def test_slips_match_but_serial_changes_do_not(self):
        qr = "https://nptel.ac.in/noc/E_Certificate/NOC26CS89S45530184503226620"
        for slip in ("NPTEL266S89S455301845", "NPTEL26CGS89S455301845"):
            self.assertTrue(n.compare_rolls(slip, self.PORTAL_ROLL, qr)["match"], slip)
        self.assertFalse(n.compare_rolls("NPTEL26CS89S455309999", self.PORTAL_ROLL, qr)["match"])
        self.assertFalse(n.compare_rolls("NPTEL25CS89S455301845", self.PORTAL_ROLL, qr)["match"])

    def test_slip_conflicting_with_qr_payload_is_a_mismatch(self):
        qr = "https://nptel.ac.in/noc/E_Certificate/NOC26CS12S999999999903226620"
        self.assertFalse(n.compare_rolls("NPTEL266S89S455301845", self.PORTAL_ROLL, qr)["match"])


def fields(roll):
    roll = n.normalize_roll(roll) or roll  # as the parser would hand it over
    return {"candidate_name": "ASHA R", "course_title": "INTRODUCTION TO QUANTUM COMPUTING",
            "roll_no": roll, "roll_no_raw": roll, "total_marks": 53}


PORTAL = {"candidate_name": "ASHA R", "course_title": "INTRODUCTION TO QUANTUM COMPUTING",
          "roll_no": RollSlipTests.PORTAL_ROLL, "total_marks": 53}
QR_OK = {"status": "SCANNED", "domain": "nptel.ac.in", "domain_authenticity": True, "is_secure": True,
         "data": "https://nptel.ac.in/noc/E_Certificate/NOC26CS89S45530184503226620"}


def official_for(roll):
    cmp = n.compare_with_portal(fields(roll), PORTAL, qr_url=QR_OK["data"])
    return cmp, {
        "attempted": True, "compared": True, "matched": bool(cmp["core_match"] and not cmp["any_mismatch"]),
        "score": cmp["score"], "checks": cmp["checks"], "core_mismatch": cmp["core_mismatch"],
        "notes": cmp["notes"], "recovered": [], "name_status": cmp["name_status"],
        "name_reason": cmp["name_reason"], "roll_status": cmp["roll_status"],
        "roll_reason": cmp["roll_reason"], "portal_fields": PORTAL, "source": "pdf_text", "error": None}


class VerdictTests(unittest.TestCase):
    def verdict(self, roll):
        _, official = official_for(roll)
        checks = n.check_fields(fields(roll), QR_OK["data"])
        return decide(QR_OK, fields(roll), checks, official, True)

    def test_one_char_roll_slip_with_everything_else_matching_is_not_fake(self):
        for slip in ("NPTEL266S89S455301845", "NPTEL26CGS89S455301845"):  # 6->C, extra G
            verdict, confidence, _, _ = self.verdict(slip)
            self.assertEqual(verdict, "GENUINE", slip)

    def test_real_serial_difference_is_still_fake(self):
        verdict, _, _, _ = self.verdict("NPTEL26CS89S455309999")
        self.assertEqual(verdict, "FAKE")

    def test_unreachable_portal_stays_unverified(self):
        f = dict(fields(None), roll_no=None, roll_no_raw=None)
        f2 = dict(fields("NPTEL26CS89S455301845"))
        official = {"attempted": True, "compared": False, "matched": False, "score": 0, "checks": {},
                    "core_mismatch": [], "notes": [], "recovered": [], "portal_fields": None,
                    "source": "unavailable", "error": "Portal did not return a PDF (inconclusive)."}
        verdict, confidence, _, _ = decide(QR_OK, f, n.check_fields(f, QR_OK["data"]), official, True)
        self.assertEqual(verdict, "UNVERIFIED")
        # roll read from the footer (NPC_10) + redirect not resolvable -> UNVERIFIED (70)
        verdict, confidence, _, _ = decide(QR_OK, f2, n.check_fields(f2, QR_OK["data"]), official, True)
        self.assertEqual((verdict, confidence), ("UNVERIFIED", 70))


if __name__ == "__main__":
    unittest.main()
