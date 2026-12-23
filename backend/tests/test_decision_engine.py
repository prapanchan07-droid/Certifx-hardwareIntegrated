import unittest

from app.decision.decision_engine import DecisionEngine


class DecisionEngineOfficialGateTests(unittest.TestCase):
    def setUp(self):
        self.engine = DecisionEngine()
        self.args = {
            "qr_result": {"domain_authenticity": False, "is_secure": False},
            "comparison": None,
            "ai_score": 0.99,
            "tamper_score": 0.01,
            "cnn_probability": 0.01,
            "rf_result": {"confidence": 0.99},
        }

    def test_ai_signal_cannot_make_unmatched_document_genuine(self):
        result = self.engine.evaluate(**self.args)
        self.assertNotEqual(result["decision"], "GENUINE")

    def test_unavailable_official_lookup_remains_unverified(self):
        result = self.engine.evaluate(**self.args, official_unavailable=True)
        self.assertEqual(result["decision"], "UNVERIFIED")

    def test_genuine_requires_secure_authentic_qr_and_full_match(self):
        result = self.engine.evaluate(
            **{
                **self.args,
                "qr_result": {"domain_authenticity": True, "is_secure": True},
                "comparison": {"score": 100},
            }
        )
        self.assertEqual(result["decision"], "GENUINE")


if __name__ == "__main__":
    unittest.main()
