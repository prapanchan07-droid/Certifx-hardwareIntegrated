"""In-memory orchestration for explicitly simulated scanner sessions."""

from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
from typing import Any, Optional
from uuid import uuid4

from fastapi import HTTPException, UploadFile
from starlette.datastructures import Headers

from app.core.report_generator import generate_pdf_report
from app.services.hsc_service import HSCVerificationService
from app.services.sslc_service import SSLCVerificationService


SIMULATION_LABEL = "SIMULATED OPERATION — virtual scanner; simulated imaging only"


class VirtualScannerSimulationService:
    """Runs a three-step virtual imaging flow through existing verification services."""

    MAX_UPLOAD_BYTES = 20 * 1024 * 1024

    def __init__(self, sslc_service=None, hsc_service=None):
        self._verification_services = {
            "sslc": sslc_service or SSLCVerificationService(),
            "hsc": hsc_service or HSCVerificationService(),
        }
        self._sessions: dict[str, dict[str, Any]] = {}

    def create_session(self, doc_type: str, owner_id: Optional[str] = None) -> dict:
        normalized_type = doc_type.lower() if isinstance(doc_type, str) else ""
        if normalized_type not in self._verification_services:
            raise HTTPException(status_code=422, detail="doc_type must be 'sslc' or 'hsc'.")

        session_id = str(uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        self._sessions[session_id] = {
            "doc_type": normalized_type,
            "owner_id": owner_id,
            "created_at": created_at,
            "step": 0,
            "step3_running": False,
            "image": None,
            "result": None,
            "report": None,
        }
        return self._public_session(session_id, self._sessions[session_id])

    async def run_step(self, session_id: str, step: int, file: Optional[UploadFile] = None,
                       owner_id: Optional[str] = None) -> dict:
        session = self._get_session(session_id, owner_id)

        if step == 1:
            if session["step"] != 0:
                raise HTTPException(status_code=409, detail="Step 1 is only available for a new session.")
            session["step"] = 1
            return self._step_response(session_id, session, 1, "Virtual scanner configured.")

        if step == 2:
            if session["step"] != 1:
                raise HTTPException(status_code=409, detail="Complete step 1 before step 2.")
            if file is None:
                raise HTTPException(status_code=422, detail="Upload a document image for simulated imaging.")
            contents = await file.read(self.MAX_UPLOAD_BYTES + 1)
            if not contents:
                raise HTTPException(status_code=400, detail="The simulated image is empty.")
            if len(contents) > self.MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="File too large (max 20 MB).")
            session["image"] = {
                "contents": contents,
                "filename": file.filename or "simulated-document.png",
                "content_type": file.content_type or "application/octet-stream",
            }
            session["step"] = 2
            return self._step_response(session_id, session, 2, "Image accepted for simulated processing.")

        if step == 3:
            if session["step3_running"] or session["step"] == 3:
                raise HTTPException(status_code=409, detail="Step 3 is already running or has completed.")
            if session["step"] != 2:
                raise HTTPException(status_code=409, detail="Complete steps 1 and 2 before step 3.")
            image = session["image"]
            upload = UploadFile(
                filename=image["filename"],
                file=BytesIO(image["contents"]),
                headers=Headers({"content-type": image["content_type"]}),
            )
            session["step3_running"] = True
            try:
                result = await self._verification_services[session["doc_type"]].verify(upload)
                if isinstance(result, dict):
                    result["data_origin"] = "simulated"
                    result["simulation_label"] = SIMULATION_LABEL
                # Commit the completed verification before PDF rendering. A report
                # rendering failure must not discard the already computed result.
                session["result"] = result
                session["step"] = 3
                session["report"] = None
                try:
                    report_data = dict(result) if isinstance(result, dict) else {}
                    report = generate_pdf_report(report_data)
                    session["report"] = report.getvalue()
                    report_url = f"/api/simulation/scanner/sessions/{session_id}/report"
                except Exception:
                    report_url = None

                response = {
                    **self._step_response(session_id, session, 3, "Existing verification service completed."),
                    "verification": result,
                    "report_status": "READY" if report_url else "UNAVAILABLE",
                }
                if report_url:
                    response["report_url"] = report_url
                return response
            finally:
                session["step3_running"] = False

        raise HTTPException(status_code=422, detail="step must be 1, 2, or 3.")

    def describe(self, session_id: str, owner_id: Optional[str] = None) -> dict:
        """Document type and uploaded file name, for history records."""
        session = self._get_session(session_id, owner_id)
        image = session["image"] or {}
        return {"doc_type": session["doc_type"], "filename": image.get("filename")}

    def get_report(self, session_id: str, owner_id: Optional[str] = None) -> bytes:
        session = self._get_session(session_id, owner_id)
        if session["step"] != 3 or session["report"] is None:
            raise HTTPException(status_code=409, detail="Complete simulated imaging step 3 before requesting a report.")
        return session["report"]

    def _get_session(self, session_id: str, owner_id: Optional[str] = None) -> dict:
        session = self._sessions.get(session_id)
        # Another user's session looks exactly like a missing one.
        if session is None or (owner_id is not None and session.get("owner_id") != owner_id):
            raise HTTPException(status_code=404, detail="Virtual scanner session not found.")
        return session

    @staticmethod
    def _public_session(session_id: str, session: dict) -> dict:
        return {
            "session_id": session_id,
            "doc_type": session["doc_type"],
            "status": "READY",
            "completed_step": session["step"],
            "created_at": session["created_at"],
            "operation_label": SIMULATION_LABEL,
            "verification_note": (
                "Verification is delegated to the existing backend service; "
                "its configured checks determine the data sources."
            ),
        }

    def _step_response(self, session_id: str, session: dict, step: int, message: str) -> dict:
        return {
            **self._public_session(session_id, session),
            "status": "COMPLETE" if step == 3 else "IN_PROGRESS",
            "step": step,
            "message": message,
        }
