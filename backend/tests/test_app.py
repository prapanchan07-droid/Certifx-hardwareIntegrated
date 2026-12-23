"""Offline API smoke tests using blank synthetic documents."""

import io
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from app.core.auth import CurrentUser, require_user
from app.main import app


class ApplicationRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        app.dependency_overrides[require_user] = lambda: CurrentUser("u-1", "t@example.test", "user")
        cls.history = patch("app.routers.academic.record_verification")
        cls.history.start()

    @classmethod
    def tearDownClass(cls):
        cls.history.stop()
        app.dependency_overrides.pop(require_user, None)

    def test_health_reports_ml_availability(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["service"], "CertifyX")
        self.assertIsInstance(body["sslc_ml_available"], bool)

    def test_sslc_and_hsc_routes_process_synthetic_image(self):
        image_buffer = io.BytesIO()
        Image.new("RGB", (850, 1100), "white").save(image_buffer, format="PNG")
        image_bytes = image_buffer.getvalue()

        for doc_type in ("sslc", "hsc"):
            with self.subTest(doc_type=doc_type):
                response = self.client.post(
                    "/api/academic/" + doc_type,
                    files={"file": ("synthetic-blank.png", image_bytes, "image/png")},
                )

                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertIn("final_decision", body)
                self.assertIn("confidence_score", body)
                self.assertNotEqual(body["final_decision"], "ERROR")

    def test_report_route_returns_pdf(self):
        response = self.client.post(
            "/api/report",
            json={
                "final_decision": "UNVERIFIED",
                "confidence_score": 0,
                "extracted_metadata": {},
                "official_verification": {"status": "UNAVAILABLE"},
                "qr_verification": {"status": "NOT_FOUND"},
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
