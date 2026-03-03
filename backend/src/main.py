from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from src.presentation.api import router as conciliation_router
from src.infrastructure.scheduler import scheduler, sync_rules_to_scheduler

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    from src.infrastructure.database import Base, engine, SessionLocal
    from src.infrastructure.models import ConciliationResultDBModel, RawDataDBModel, DataSourceDBModel, MappingRuleDBModel
    
    db = SessionLocal()
    try:
        sync_rules_to_scheduler(db)
    finally:
        db.close()
        
    scheduler.start()
    yield
    # Shutdown
    scheduler.shutdown()

app = FastAPI(
    title="Sistema Centralizado de Conciliaciones",
    description="API para la orquestación y ejecución de cruces de información entre múltiples aplicativos.",
    version="1.0.0",
    lifespan=lifespan
)

app.include_router(conciliation_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # Configure properly for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health", status_code=200, response_class=PlainTextResponse)
async def health_check():
    return "ok"
