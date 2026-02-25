from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from contextlib import asynccontextmanager
from src.presentation.api import router as conciliation_router, trigger_scheduled_conciliation

scheduler = AsyncIOScheduler()

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    from src.infrastructure.database import Base, engine
    from src.infrastructure.models import ConciliationResultDBModel, RawDataDBModel, DataSourceDBModel, MappingRuleDBModel
    
    # Ejemplo: Configurar un job para ejecutarse todos los dias a las 23:00
    scheduler.add_job(
        trigger_scheduled_conciliation, 
        'cron', 
        hour=23, 
        minute=0, 
        args=["config_diaria_cbs_ah"],
        id="cruce_diario_job"
    )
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

@app.get("/health")
async def health_check():
    return {"status": "ok", "message": "Conciliation API is running"}
