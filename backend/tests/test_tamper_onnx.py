import os
import unittest
from unittest import mock

import numpy as np

from app.core import tamper_onnx
from app.core.tamper_onnx import TamperScorer, ela_map


class FakeSession:
    def __init__(self, logit=2.0, fail=False):
        self.logit, self.fail, self.calls = logit, fail, []

    def get_inputs(self):
        return [type("I", (), {"name": "ela"})()]

    def run(self, _outputs, feed):
        if self.fail:
            raise RuntimeError("boom secret-prompt")
        self.calls.append(feed)
        return [np.array([[self.logit]], np.float32)]


def image(h=300, w=400):
    return (np.random.RandomState(0).rand(h, w, 3) * 255).astype(np.uint8)


class ElaTests(unittest.TestCase):
    def test_shape_range_and_determinism(self):
        a, b = ela_map(image()), ela_map(image())
        self.assertEqual(a.shape, (3, 224, 224))
        self.assertEqual(a.dtype, np.float32)
        self.assertTrue(0.0 <= a.min() and a.max() <= 1.0)
        np.testing.assert_array_equal(a, b)

    def test_large_image_is_capped(self):
        self.assertEqual(ela_map(image(2000, 2400)).shape, (3, 224, 224))


class FromEnvTests(unittest.TestCase):
    def test_unset_returns_none(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("NPTEL_TAMPER_ONNX", None)
            self.assertIsNone(TamperScorer.from_env("nptel"))

    def test_missing_path_returns_none(self):
        with mock.patch.dict(os.environ, {"HSC_TAMPER_ONNX": "C:/nope/none.onnx"}):
            self.assertIsNone(TamperScorer.from_env("hsc"))

    def test_invalid_file_returns_none(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".onnx", delete=False) as fh:
            fh.write(b"not an onnx model")
        try:
            with mock.patch.dict(os.environ, {"HSC_TAMPER_ONNX": fh.name}):
                self.assertIsNone(TamperScorer.from_env("hsc"))
        finally:
            os.unlink(fh.name)

    def test_unknown_doc_type(self):
        self.assertIsNone(TamperScorer.from_env("sslc"))
        self.assertIsNone(TamperScorer.from_env(""))

    def test_doc_type_routing(self):
        seen = []
        with mock.patch.dict(os.environ, {"NPTEL_TAMPER_ONNX": "n.onnx", "HSC_TAMPER_ONNX": "h.onnx"}), \
                mock.patch.object(TamperScorer, "from_path", side_effect=lambda p, d: seen.append((p, d))):
            TamperScorer.from_env("nptel")
            TamperScorer.from_env("HSC")
        self.assertEqual(seen, [("n.onnx", "nptel"), ("h.onnx", "hsc")])


class ScoreTests(unittest.TestCase):
    def test_sigmoid_of_logit_and_input_shape(self):
        s = FakeSession(logit=2.0)
        p = TamperScorer(s, "nptel").score(image())
        self.assertAlmostEqual(p, 1 / (1 + np.exp(-2.0)), places=6)
        self.assertEqual(s.calls[0]["ela"].shape, (1, 3, 224, 224))

    def test_failure_returns_none_without_leaking(self):
        with self.assertLogs(tamper_onnx.logger, "WARNING") as logs:
            self.assertIsNone(TamperScorer(FakeSession(fail=True), "hsc").score(image()))
        self.assertNotIn("secret-prompt", "".join(logs.output))
        self.assertIn("RuntimeError", "".join(logs.output))


class ServiceIntegrationTests(unittest.TestCase):
    def _service(self, cls):
        svc = cls()
        svc._tamper_scorer_ready = False
        svc._tamper_scorer = None
        return svc

    def test_unset_keeps_heuristic_path(self):
        from app.services.nptel_service import NPTELVerificationService
        svc = self._service(NPTELVerificationService)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("NPTEL_TAMPER_ONNX", None)
            self.assertIsNone(svc.onnx_tamper(image()))

    def test_each_service_uses_its_own_model(self):
        from app.services.hsc_service import HSCVerificationService
        from app.services.nptel_service import NPTELVerificationService
        built = []

        def fake_from_env(doc):
            built.append(doc)
            return TamperScorer(FakeSession(logit=0.0), doc)

        with mock.patch.object(TamperScorer, "from_env", side_effect=fake_from_env):
            n, h = self._service(NPTELVerificationService), self._service(HSCVerificationService)
            self.assertAlmostEqual(n.onnx_tamper(image()), 0.5)
            self.assertAlmostEqual(h.onnx_tamper(image()), 0.5)
            n.onnx_tamper(image())  # cached, not rebuilt
        self.assertEqual(built, ["nptel", "hsc"])


if __name__ == "__main__":
    unittest.main()


# ---- NPTEL verdict gating with the tamper score -----------------------------------------

from app.services.nptel_service import tamper_gate  # noqa: E402


class TamperGateTests(unittest.TestCase):
    def gate(self, verdict, prob, official_match=False, compared=False, threshold=0.74):
        return tamper_gate(verdict, 70, "reason", ["note"], prob, threshold, official_match, compared)

    def test_portal_confirmed_certificate_stays_genuine_with_telemetry(self):
        with self.assertLogs("app.services.nptel_service", "INFO") as logs:
            v, c, _, expl, info = self.gate("GENUINE", 0.92, official_match=True, compared=True)
        self.assertEqual((v, c), ("GENUINE", 70))
        self.assertEqual(info["status"], "telemetry_overridden_by_portal")
        self.assertTrue(info["flagged"] and info["decoupled_by_official_match"])
        self.assertEqual((info["probability"], info["threshold"]), (0.92, 0.74))
        self.assertIn("92%", expl[-1])
        self.assertIn("verdict kept", "".join(logs.output))

    def test_unverified_with_high_score_escalates_to_suspicious(self):
        for prob in (0.74, 0.92):
            v, c, reason, expl, info = self.gate("UNVERIFIED", prob)
            self.assertEqual(v, "SUSPICIOUS")
            self.assertEqual(info["status"], "escalated")
            self.assertIn("tamper score", expl[-1])
            self.assertIn("could not confirm", reason)

    def test_below_threshold_or_other_verdicts_are_telemetry_only(self):
        self.assertEqual(self.gate("UNVERIFIED", 0.73)[0], "UNVERIFIED")
        self.assertEqual(self.gate("UNVERIFIED", 0.73)[4]["status"], "telemetry")
        self.assertEqual(self.gate("FAKE", 0.99)[0], "FAKE")
        self.assertEqual(self.gate("SUSPICIOUS", 0.99)[0], "SUSPICIOUS")
        # a portal comparison happened (even a failed one): the score alone does not change the verdict
        self.assertEqual(self.gate("UNVERIFIED", 0.99, compared=True)[0], "UNVERIFIED")


class NptelServiceTamperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import test_nptel as T
        cls.T = T
        cls.helper = T.ServiceTests("run_verify")
        cls.helper.service = T.NPTELVerificationService()

    def setUp(self):
        import asyncio
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)  # other tests may have closed the default loop

    def tearDown(self):
        self._loop.close()

    def run_it(self, prob, portal):
        svc = self.helper.service
        with mock.patch.object(svc, "onnx_tamper", return_value=prob), \
                mock.patch.object(svc, "onnx_tamper_threshold", return_value=0.74):
            if portal:
                res, _ = self.helper.run_with_portal(dict(self.T.ServiceTests.PORTAL))
            else:
                res, _ = self.helper.run_with_portal(None, download=(None, "Portal unreachable."))
        return res

    def test_portal_genuine_with_high_tamper_score_stays_genuine(self):
        res = self.run_it(0.92, portal=True)
        self.assertEqual(res["final_decision"], "GENUINE")
        ta = res["nptel_verification"]["tamper_analysis"]
        self.assertEqual((ta["probability"], ta["threshold"], ta["status"]),
                         (0.92, 0.74, "telemetry_overridden_by_portal"))
        self.assertTrue(res["decision_details"]["compression_decoupled"])
        self.assertEqual(res["tamper_probability"], 0.92)

    def test_portal_unavailable_with_high_score_becomes_suspicious(self):
        res = self.run_it(0.8, portal=False)
        self.assertEqual(res["final_decision"], "SUSPICIOUS")
        self.assertEqual(res["nptel_verification"]["tamper_analysis"]["status"], "escalated")
        self.assertTrue(any("tamper score" in line for line in res["decision_explanation"]))

    def test_portal_unavailable_with_low_score_stays_unverified(self):
        res = self.run_it(0.3, portal=False)
        self.assertEqual(res["final_decision"], "UNVERIFIED")
        self.assertEqual(res["nptel_verification"]["tamper_analysis"]["status"], "telemetry")

    def test_no_model_reports_not_available(self):
        res = self.run_it(None, portal=False)
        self.assertEqual(res["final_decision"], "UNVERIFIED")
        self.assertEqual(res["nptel_verification"]["tamper_analysis"]["status"], "not_available")
        self.assertIsNone(res["tamper_probability"])


class ThresholdFromSidecarTests(unittest.TestCase):
    def test_threshold_defaults_and_scorer_attribute(self):
        s = TamperScorer(FakeSession(), "nptel")
        self.assertEqual(s.threshold, 0.74)
        self.assertEqual(TamperScorer(FakeSession(), "nptel", threshold=0.5).threshold, 0.5)
