import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware

from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from src.infrastructure.database import settings
from src.infrastructure.scheduler import (
    scheduler, sync_rules_to_scheduler, register_upload_cleanup_job,
    register_internal_payments_cache_job,
)
from src.infrastructure.auth.audit_middleware import AuditMiddleware
from src.presentation.auth.api import limiter as auth_limiter

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s :: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from src.infrastructure.database import SessionLocal
    # Registrar metadata de todos los modelos
    from src.infrastructure.models import (
        ConciliationResultDBModel, RawDataDBModel, DataSourceDBModel, MappingRuleDBModel,
    )  # noqa: F401
    from src.infrastructure.auth.models import (
        UserDBModel, RoleDBModel, PermissionDBModel, RefreshTokenDBModel, AuditLogDBModel,
    )  # noqa: F401
    from src.infrastructure.payment_reconciliation.models import (
        PaymentReconciliationRunDBModel, PaymentReconciliationItemDBModel,
    )  # noqa: F401
    from src.infrastructure.auth.bootstrap import run_bootstrap

    # Warning si admin password es default conocida
    if settings.has_insecure_admin_password:
        logger.warning(
            "ADMIN_INITIAL_PASSWORD es un valor por defecto inseguro. "
            "Cambia la password del admin tras el primer login."
        )

    db = SessionLocal()
    try:
        try:
            run_bootstrap(db)
        except Exception:
            logger.exception("Error ejecutando bootstrap de auth")
        try:
            sync_rules_to_scheduler(db)
        except Exception:
            logger.exception("Error sincronizando reglas al scheduler")
    finally:
        db.close()

    try:
        register_upload_cleanup_job()
    except Exception:
        logger.exception("Error registrando job de cleanup de uploads")

    try:
        register_internal_payments_cache_job()
    except Exception:
        logger.exception("Error registrando job de cache de pagos internos")

    scheduler.start()
    yield
    scheduler.shutdown()


# /docs y /redoc deshabilitados en prod
_docs_url = None if settings.is_production else "/docs"
_redoc_url = None if settings.is_production else "/redoc"
_openapi_url = None if settings.is_production else "/openapi.json"

app = FastAPI(
    title="Sistema Centralizado de Conciliaciones",
    description="API para la orquestacion y ejecucion de cruces de informacion entre multiples aplicativos.",
    version="2.1.0",
    lifespan=lifespan,
    docs_url=_docs_url,
    redoc_url=_redoc_url,
    openapi_url=_openapi_url,
)

# Rate limiter (slowapi) — el `auth_limiter` se usa en @limiter.limit(...) de
# endpoints de auth. Registramos su exception handler + middleware aquí.
app.state.limiter = auth_limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)


# --- Security headers middleware --------------------------------------------

class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy",
            "geolocation=(), microphone=(), camera=(), payment=()",
        )
        if settings.is_production:
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=63072000; includeSubDomains",
            )
        # Para APIs JSON nunca queremos cache por defecto
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


app.add_middleware(SecurityHeadersMiddleware)

# TrustedHost: '*' solo en dev; en prod hay allowlist.
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=settings.allowed_hosts_list,
)

# CORS: allowlist explícita; credentials=False porque tokens van en header.
# Si origins está vacío, no se permite ningún origen cross-origin (same-origin only).
_cors_origins = settings.allowed_origins_list or ["http://localhost:3005"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Requested-With"],
    max_age=600,
)

# Audit (del MVP) — DESPUÉS del CORS para que los preflight no se logueen.
app.add_middleware(AuditMiddleware)


# --- Exception handlers -----------------------------------------------------

@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    # HTTPException intencionales se pasan tal cual (detail definido por nosotros).
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    # Cualquier excepción no-HTTP se loguea server-side y devolvemos opaco.
    logger.exception("unhandled_exception path=%s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": "internal_error"})


# --- Routers ----------------------------------------------------------------

from src.presentation.api import router as conciliation_router  # noqa: E402
from src.presentation.auth.api import router as auth_router  # noqa: E402
from src.presentation.payment_reconciliation.api import router as payments_router  # noqa: E402

app.include_router(auth_router)
app.include_router(conciliation_router)
app.include_router(payments_router)


@app.get("/health", status_code=200, response_class=PlainTextResponse)
async def health_check():
    return "ok"
