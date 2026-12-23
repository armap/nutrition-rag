from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth import router as auth_router
from app.api.routes import router
from app.api.traces import router as traces_router
from app.api.workspaces import router as workspaces_router
from app.core.config import get_settings
from app.observability.otel import init_otel

settings = get_settings()

# Initialize OpenTelemetry if enabled (safe to call multiple times)
init_otel(settings.app_name)

app = FastAPI(
    title=settings.app_name,
    description="Research-grounded nutrition information API",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app.include_router(router)
app.include_router(auth_router)
app.include_router(workspaces_router)
app.include_router(traces_router)
