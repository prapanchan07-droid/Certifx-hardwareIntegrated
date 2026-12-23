"""Regression tests for SSLC decision-engine fallback behavior."""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from app.services.sslc_service import SSLCVerificationService


class SSLCVerificationServiceDecisionTests(unittest.IsolatedAsyncioTestCase):
    def make_service(self, ml_block):
        service = SSLCVerificationService()
        image = SimpleNamespace(shape=(100, 100, 3))

        service.load_document = AsyncMock(return_value=(image, False))
        service.preprocess_document = Mock(return_value=image)
        service.extract_qr = Mock(return_value={"domain_authenticity": False})
        service.extract_ocr = Mock(return_value={})
        service.verify_official = Mock(return_value=(
            {"error": "offline"}, None, 0, True
        ))
        service.build_display_metadata = Mock(return_value={})
        service.analyze_ai = Mock(return_value=(0.6, 0.4))
        service.run_ml = Mock(return_value=("UNVERIFIED", 50, ml_block))
        service.build_response = Mock(side_effect=lambda *args: {
            "final_decision": args[0],
            "confidence_score": args[1],
        })
        return service

    async def test_missing_ml_models_keep_formula_fallback(self):
        service = self.make_service(ml_block=None)
        service.decision_engine.evaluate = Mock(side_effect=AssertionError(
            "decision engine must not index missing ML values"
        ))

        result = await service.verify(SimpleNamespace(filename="sample.jpg"))

        self.assertEqual(result["final_decision"], "UNVERIFIED")
        self.assertEqual(result["confidence_score"], 50)
        service.decision_engine.evaluate.assert_not_called()

    async def test_officially_unavailable_result_stays_unverified_with_ml(self):
        ml_block = {
            "cnn_tamper_prob": 0.12,
            "rf_probability": 0.82,
            "raw_verdict": "GENUINE",
            "override_applied": "stale override",
        }
        service = self.make_service(ml_block=ml_block)
        expected = {
            "decision": "GENUINE",
            "confidence": 99,
            "reason": "Signals align.",
            "explanation": ["Matched"],
            "details": {"qr_verified": True},
        }
        service.decision_engine.evaluate = Mock(return_value=expected)

        result = await service.verify(SimpleNamespace(filename="sample.jpg"))

        self.assertEqual(result["final_decision"], "UNVERIFIED")
        self.assertEqual(result["confidence_score"], 99)
        self.assertEqual(result["decision_reason"], "Signals align.")
        self.assertEqual(result["decision_explanation"], ["Matched"])
        self.assertEqual(result["decision_details"], {"qr_verified": True})
        service.decision_engine.evaluate.assert_called_once()
        self.assertTrue(service.decision_engine.evaluate.call_args.kwargs["official_unavailable"])
        self.assertEqual(ml_block["verdict"], "UNVERIFIED")
        self.assertEqual(ml_block["confidence"], 99)
        self.assertIn("Result: UNVERIFIED.", ml_block["explanation"])
        self.assertIn(
            "QR code could not be verified against a government domain",
            ml_block["explanation"],
        )
        self.assertEqual(ml_block["explanation_source"], "template")
        self.assertNotIn("override_applied", ml_block)

    async def test_insecure_qr_cannot_keep_ml_genuine_or_override_explanation(self):
        ml_block = {
            "cnn_tamper_prob": 0.05,
            "rf_probability": 0.95,
            "raw_verdict": "FAKE",
            "top_factors": [],
            "override_applied": "stale override",
        }
        service = self.make_service(ml_block=ml_block)
        service.extract_qr.return_value = {
            "domain_authenticity": True,
            "is_secure": False,
        }
        service.verify_official.return_value = (
            {"success": True},
            {
                "score": 100,
                "checks": {"candidate_name_match": True, "roll_no_match": False},
            },
            1.0,
            False,
        )
        service.run_ml = Mock(return_value=("GENUINE", 95, ml_block))

        result = await service.verify(SimpleNamespace(filename="sample.jpg"))

        self.assertEqual(result["final_decision"], "SUSPICIOUS")
        self.assertEqual(ml_block["verdict"], "SUSPICIOUS")
        self.assertEqual(ml_block["confidence"], result["confidence_score"])
        self.assertIn("Result: SUSPICIOUS.", ml_block["explanation"])
        self.assertIn("Candidate name matched the official record", ml_block["explanation"])
        self.assertIn("roll number did not match", ml_block["explanation"])
        self.assertIn(
            "QR code could not be verified against a government domain",
            ml_block["explanation"],
        )
        self.assertEqual(ml_block["explanation_source"], "template")
        self.assertNotIn("override_applied", ml_block)


if __name__ == "__main__":
    unittest.main()
