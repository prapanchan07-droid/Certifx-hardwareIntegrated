from fastapi import APIRouter, BackgroundTasks, Depends, File, UploadFile
from fastapi.responses import StreamingResponse

from app.core.auth import CurrentUser, require_user
from app.core.history import record_verification
from app.services.simulation_service import VirtualScannerSimulationService


router = APIRouter(prefix="/api/simulation/scanner", tags=["Simulated Operations"])
simulation_service = VirtualScannerSimulationService()


@router.post("/sessions")
async def create_virtual_scanner_session(
    payload: dict, user: CurrentUser = Depends(require_user)
):
    """Create an in-memory virtual scanner session (no physical scanner used)."""
    return simulation_service.create_session(payload.get("doc_type", ""), owner_id=user.id)


@router.post("/sessions/{session_id}/imaging/step-1")
async def simulated_imaging_step_1(session_id: str, user: CurrentUser = Depends(require_user)):
    return await simulation_service.run_step(session_id, 1, owner_id=user.id)


@router.post("/sessions/{session_id}/imaging/step-2")
async def simulated_imaging_step_2(
    session_id: str,
    file: UploadFile = File(...),
    user: CurrentUser = Depends(require_user),
):
    return await simulation_service.run_step(session_id, 2, file, owner_id=user.id)


@router.post("/sessions/{session_id}/imaging/step-3")
async def simulated_imaging_step_3(
    session_id: str,
    background_tasks: BackgroundTasks,
    user: CurrentUser = Depends(require_user),
):
    response = await simulation_service.run_step(session_id, 3, owner_id=user.id)
    info = simulation_service.describe(session_id, user.id)
    background_tasks.add_task(
        record_verification, user, info["doc_type"], info["filename"],
        response.get("verification"),
    )
    return response


@router.get("/sessions/{session_id}/report")
async def simulated_session_report(session_id: str, user: CurrentUser = Depends(require_user)):
    pdf = simulation_service.get_report(session_id, user.id)
    return StreamingResponse(
        iter([pdf]),
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=simulated_verification_report.pdf"},
    )
