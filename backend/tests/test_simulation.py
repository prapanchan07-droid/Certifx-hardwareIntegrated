"""Coverage for virtual scanner orchestration and optional report fields."""

import unittest
import asyncio
from io import BytesIO
from unittest.mock import patch

from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient
from reportlab.platypus import Paragraph as ReportLabParagraph

from app.core.auth import CurrentUser, require_user
from app.core.report_generator import generate_pdf_report
from app.main import app
from app.routers.simulation import simulation_service
from app.services.simulation_service import VirtualScannerSimulationService


class _StubVerificationService:
    async def verify(self, upload):
        return {
            "final_decision": "UNVERIFIED",
            "confidence_score": 40,
            "extracted_metadata": {},
            "official_verification": None,
            "qr_verification": {"status": "NOT_FOUND"},
        }


class SimulationRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        app.dependency_overrides[require_user] = lambda: CurrentUser("u-1", None, "user")
        cls.history = patch("app.routers.simulation.record_verification")
        cls.history.start()

    @classmethod
    def tearDownClass(cls):
        cls.history.stop()
        app.dependency_overrides.pop(require_user, None)

    def setUp(self):
        simulation_service._sessions.clear()
        self.original_sslc = simulation_service._verification_services["sslc"]
        simulation_service._verification_services["sslc"] = _StubVerificationService()

    def tearDown(self):
        simulation_service._verification_services["sslc"] = self.original_sslc
        simulation_service._sessions.clear()

    def test_three_step_simulation_generates_downloadable_report(self):
        created = self.client.post(
            "/api/simulation/scanner/sessions", json={"doc_type": "sslc"}
        )
        self.assertEqual(created.status_code, 200)
        session = created.json()
        self.assertIn("SIMULATED OPERATION", session["operation_label"])
        self.assertIn("simulated imaging only", session["operation_label"])
        self.assertIn("existing backend service", session["verification_note"])
        session_id = session["session_id"]

        step_1 = self.client.post(
            f"/api/simulation/scanner/sessions/{session_id}/imaging/step-1"
        )
        self.assertEqual(step_1.status_code, 200)
        self.assertEqual(step_1.json()["step"], 1)

        step_2 = self.client.post(
            f"/api/simulation/scanner/sessions/{session_id}/imaging/step-2",
            files={"file": ("synthetic.png", b"simulated image bytes", "image/png")},
        )
        self.assertEqual(step_2.status_code, 200)
        self.assertEqual(step_2.json()["step"], 2)

        step_3 = self.client.post(
            f"/api/simulation/scanner/sessions/{session_id}/imaging/step-3"
        )
        self.assertEqual(step_3.status_code, 200)
        self.assertEqual(step_3.json()["step"], 3)
        self.assertIn("report_url", step_3.json())
        self.assertEqual(step_3.json()["verification"]["data_origin"], "simulated")
        self.assertEqual(
            step_3.json()["verification"]["simulation_label"],
            session["operation_label"],
        )

        report = self.client.get(step_3.json()["report_url"])
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report.headers["content-type"], "application/pdf")
        self.assertTrue(report.content.startswith(b"%PDF"))

    def test_step_order_is_enforced(self):
        created = self.client.post(
            "/api/simulation/scanner/sessions", json={"doc_type": "hsc"}
        )
        session_id = created.json()["session_id"]

        response = self.client.post(
            f"/api/simulation/scanner/sessions/{session_id}/imaging/step-3"
        )
        self.assertEqual(response.status_code, 409)

    def test_report_handles_missing_or_none_official_verification(self):
        for official in (None, {}, {"status": "MATCHED"}):
            with self.subTest(official=official):
                pdf = generate_pdf_report({
                    "final_decision": "UNVERIFIED",
                    "official_verification": official,
                })
                self.assertTrue(pdf.getvalue().startswith(b"%PDF"))

    def test_report_handles_bad_container_types_and_escapes_markup(self):
        paragraphs = []

        def capture_paragraph(text, style):
            paragraphs.append(text)
            return ReportLabParagraph(text, style)

        with patch("app.core.report_generator.Paragraph", side_effect=capture_paragraph):
            pdf = generate_pdf_report({
                "final_decision": "SUSPICIOUS <candidate>",
                "extracted_metadata": None,
                "qr_verification": "invalid container",
                "simulation_label": "Virtual <scanner> & test",
            })

        self.assertTrue(pdf.getvalue().startswith(b"%PDF"))
        self.assertTrue(any("&lt;candidate&gt;" in paragraph for paragraph in paragraphs))
        self.assertTrue(any("Virtual &lt;scanner&gt; &amp; test" in paragraph for paragraph in paragraphs))


class _SlowSimulationVerifier:
    def __init__(self):
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    async def verify(self, upload):
        self.entered.set()
        await self.release.wait()
        return {"final_decision": "UNVERIFIED", "extracted_metadata": {}}


class SimulationConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    async def make_ready_session(self, verifier):
        service = VirtualScannerSimulationService(
            sslc_service=verifier,
            hsc_service=verifier,
        )
        session_id = service.create_session("sslc")["session_id"]
        await service.run_step(session_id, 1)
        await service.run_step(
            session_id,
            2,
            UploadFile(filename="document.png", file=BytesIO(b"image")),
        )
        return service, session_id

    async def test_duplicate_step_three_while_running_and_after_completion_returns_409(self):
        verifier = _SlowSimulationVerifier()
        service, session_id = await self.make_ready_session(verifier)
        first_call = asyncio.create_task(service.run_step(session_id, 3))
        await verifier.entered.wait()

        with self.assertRaises(HTTPException) as running_error:
            await service.run_step(session_id, 3)
        self.assertEqual(running_error.exception.status_code, 409)

        verifier.release.set()
        result = await first_call
        self.assertEqual(result["step"], 3)

        with self.assertRaises(HTTPException) as completed_error:
            await service.run_step(session_id, 3)
        self.assertEqual(completed_error.exception.status_code, 409)

    async def test_report_render_failure_preserves_completed_verification(self):
        class Verifier:
            async def verify(self, upload):
                return {"final_decision": "UNVERIFIED", "extracted_metadata": {}}

        service, session_id = await self.make_ready_session(Verifier())
        with patch("app.services.simulation_service.generate_pdf_report", side_effect=ValueError("bad text")):
            response = await service.run_step(session_id, 3)

        self.assertEqual(response["report_status"], "UNAVAILABLE")
        self.assertEqual(response["verification"]["final_decision"], "UNVERIFIED")
        self.assertEqual(service._sessions[session_id]["result"]["final_decision"], "UNVERIFIED")
        with self.assertRaises(HTTPException) as duplicate_error:
            await service.run_step(session_id, 3)
        self.assertEqual(duplicate_error.exception.status_code, 409)


if __name__ == "__main__":
    unittest.main()
