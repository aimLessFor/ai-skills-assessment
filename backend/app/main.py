from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.calibration import router as calibration
from app.api import router
from app.workspace import router as workspace
from app.accounts import router as accounts
from app.management import router as management
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse

app = FastAPI(title="SkillAI API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.include_router(router)
app.include_router(accounts)
app.include_router(management)
app.include_router(workspace)
app.include_router(calibration)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # FastAPI normally echoes invalid input, which can include a password or invitation.
    if request.url.path in {"/api/auth/recover", "/api/auth/register", "/api/admin/hr", "/api/invitations/accept"}:
        return JSONResponse(status_code=422, content={"detail": "Проверьте введённые данные"})
    return await request_validation_exception_handler(request, exc)


@app.get("/api/mode")
def mode():
    import os
    return {"mode": "live" if os.getenv("LLM_MODE") == "live" else "mock"}


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "skillai-api"}
