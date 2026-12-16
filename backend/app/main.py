"""
FastAPI Application Entrypoint.
Initializes app, CORS middleware, and mounts API routers.
"""
import math

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.core.config import ALLOWED_ORIGINS
from app.api.auth import router as auth_router
from app.api.audit import router as audit_router
from app.api.export import router as export_router

app = FastAPI(
    title="Human-in-the-Loop Financial Filing Auditor API",
    description="Agentic AI backend for financial filing extraction, validation, and human review.",
    version="0.2.0",
)

# CORS configuration allowing environment-configured frontend origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _json_safe_validation_error(error: dict) -> dict:
    """
    Makes validation errors JSON-serialisable.

    Pydantic reports the rejected input verbatim. For a non-finite numeric
    correction that input is ``NaN``/``Infinity``, which the JSON response
    encoder cannot serialise. The value is replaced with a readable string so
    the client receives a normal 422 instead of a 500.
    """
    safe = dict(error)
    value = safe.get("input")
    if isinstance(value, float) and not math.isfinite(value):
        safe["input"] = str(value)
    return safe


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
):
    return JSONResponse(
        status_code=422,
        content={
            "detail": [_json_safe_validation_error(error) for error in exc.errors()]
        },
    )

# Mount API Routers
app.include_router(auth_router, prefix="/api")
app.include_router(audit_router, prefix="/api")
app.include_router(export_router, prefix="/api")


@app.get("/")
def root():
    return {
        "message": "Human-in-the-Loop Financial Filing Auditor API is running",
        "docs_url": "/docs",
        "phase": "Phase 1 - Scaffolding & Foundation",
    }


@app.get("/health")
def health_check():
    return {"status": "healthy", "service": "auditor-backend"}
