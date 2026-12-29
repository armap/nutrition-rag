from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth import router as auth_router
from app.api.routes import router
from app.api.traces import router as traces_router
from app.api.workspaces import router as workspaces_router
from app.core.config import get_settings
from app.observability.langsmith import init_langsmith
from app.observability.otel import init_otel

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    description="Research-grounded nutrition information API",
    version="0.1.0",
)

# Initialize OpenTelemetry after app creation so FastAPI can be instrumented directly.
init_otel(app, settings.app_name)
init_langsmith()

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
