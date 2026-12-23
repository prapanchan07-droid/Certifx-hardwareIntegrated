from fastapi import APIRouter, BackgroundTasks, Depends, UploadFile, File

from app.core.auth import CurrentUser, require_user
from app.core.history import record_verification
from app.services.sslc_service import SSLCVerificationService
from app.services.hsc_service import HSCVerificationService
from app.services.nptel_service import NPTELVerificationService

router = APIRouter(
    prefix="/api/academic",
    tags=["Academic Documents"]
)

sslc_service = SSLCVerificationService()
hsc_service = HSCVerificationService()
nptel_service = NPTELVerificationService()


@router.post("/sslc")
async def verify_sslc(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user: CurrentUser = Depends(require_user),
):
    result = await sslc_service.verify(file)
    background_tasks.add_task(record_verification, user, "sslc", file.filename, result)
    return result


@router.post("/hsc")
async def verify_hsc(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user: CurrentUser = Depends(require_user),
):
    result = await hsc_service.verify(file)
    background_tasks.add_task(record_verification, user, "hsc", file.filename, result)
    return result


@router.post("/nptel")
async def verify_nptel(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user: CurrentUser = Depends(require_user),
):
    result = await nptel_service.verify(file)
    background_tasks.add_task(record_verification, user, "nptel", file.filename, result)
    return result
