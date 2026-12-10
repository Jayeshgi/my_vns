from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.v1 import auth, calls, owners, payment_events, payments, plans, public, vehicles
from app.core.config import settings
from app.db.session import get_db

app = FastAPI(
    title=settings.app_name,
    docs_url="/docs",
    redoc_url=None,
    openapi_url="/openapi.json" if settings.app_env == "development" else None,
    swagger_ui_parameters={"validatorUrl": None},
)


@app.middleware("http")
async def protect_transport(request, call_next):
    if settings.app_env == "production" and request.url.scheme != "https":
        return JSONResponse(
            status_code=403, content={"detail": "Use HTTPS to access VNS."}
        )
    response = await call_next(request)
    if request.url.path.startswith(("/api/", "/health", "/scan", "/registration")):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Validation input can contain OTPs, profile details and entire request bodies.
    fields = [{"loc": issue["loc"], "msg": issue["msg"]} for issue in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": fields})


if settings.app_env == "development" and settings.dev_web_origins:
    app.add_middleware(CORSMiddleware, allow_origins=settings.dev_web_origins,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                       allow_headers=["Authorization", "Content-Type", "X-Call-Key"])

app.include_router(calls.router, prefix="/api/v1")
app.include_router(payment_events.router, prefix="/api/v1")
app.include_router(auth.router, prefix="/api/v1")
app.include_router(vehicles.router, prefix="/api/v1")
app.include_router(
    public.router, prefix="/api/v1", dependencies=[Depends(get_current_user)]
)
app.include_router(owners.router, prefix="/api/v1")
app.include_router(plans.router, prefix="/api/v1")
app.include_router(
    payments.router, prefix="/api/v1", dependencies=[Depends(get_current_user)]
)


@app.get("/health", dependencies=[Depends(get_current_user)])
async def health():
    return {"status": "ok"}


@app.get("/health/db", dependencies=[Depends(get_current_user)])
async def health_db(db: AsyncSession = Depends(get_db)):
    await db.execute(text("SELECT 1"))
    return {"db": "ok"}
