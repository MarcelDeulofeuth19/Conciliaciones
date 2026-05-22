import logging
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from src.presentation.api import router as conciliation_router
from src.presentation.auth.api import router as auth_router
from src.presentation.payment_reconciliation.api import router as payments_router
from src.infrastructure.scheduler import scheduler, sync_rules_to_scheduler
from src.infrastructure.auth.audit_middleware import AuditMiddleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s :: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from src.infrastructure.database import SessionLocal
    # Importar todos los modelos para registrar metadata
    from src.infrastructure.models import (
        ConciliationResultDBModel, RawDataDBModel, DataSourceDBModel, MappingRuleDBModel
    )
    from src.infrastructure.auth.models import (
        UserDBModel, RoleDBModel, PermissionDBModel, RefreshTokenDBModel, AuditLogDBModel
    )
    from src.infrastructure.payment_reconciliation.models import (
        PaymentReconciliationRunDBModel, PaymentReconciliationItemDBModel,
    )
    from src.infrastructure.auth.bootstrap import run_bootstrap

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

    scheduler.start()
    yield
    scheduler.shutdown()


app = FastAPI(
    title="Sistema Centralizado de Conciliaciones",
    description="API para la orquestacion y ejecucion de cruces de informacion entre multiples aplicativos.",
    version="2.0.0",
    lifespan=lifespan,
)

# CORS antes de los routers
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Middleware de auditoria (se ejecuta antes que el endpoint)
app.add_middleware(AuditMiddleware)

# Routers
app.include_router(auth_router)
app.include_router(conciliation_router)
app.include_router(payments_router)


@app.get("/health", status_code=200, response_class=PlainTextResponse)
async def health_check():
    return "ok"
