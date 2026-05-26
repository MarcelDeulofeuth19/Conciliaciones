from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List, Optional


# Sentinel placeholder values que NUNCA deben pasar a producción.
_INSECURE_JWT_DEFAULTS = {
    "CHANGE-ME-IN-PRODUCTION-USE-OPENSSL-RAND-HEX-32",
    "change-me",
    "secret",
    "",
}
_INSECURE_DB_DEFAULTS = {
    "postgresql://admin:adminpassword@localhost:5432/conciliaciones",
}
_INSECURE_ADMIN_DEFAULTS = {"ChangeMe!2026", "changeme", "admin", "password"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # App DB (Postgres local). Sin default seguro — si falta env var, fail loud.
    DATABASE_URL: str

    # JWT / Auth — JWT_SECRET_KEY obligatorio, validado para no aceptar placeholders.
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    # 15 min de access reduce ventana post-logout (no hay denylist).
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    PASSWORD_MIN_LENGTH: int = 12

    # Bootstrap admin — password obligatoria y validada en prod.
    ADMIN_EMAIL: str = "admin@alocredit.co"
    ADMIN_INITIAL_PASSWORD: str
    ADMIN_FULL_NAME: str = "Administrador"

    # Entorno
    ENV: str = "production"
    TZ: str = "America/Bogota"

    # CORS / TrustedHost — coma-separadas
    ALLOWED_ORIGINS: str = ""
    ALLOWED_HOSTS: str = "*"

    # Uploads
    UPLOAD_DIR: str = "/app/data/uploads"
    MAX_UPLOAD_SIZE: int = 25 * 1024 * 1024  # 25 MB
    MAX_EXCEL_ROWS: int = 1_000_000

    # MySQL alocreditprod
    MYSQL_ALOCREDIT_HOST: Optional[str] = None
    MYSQL_ALOCREDIT_PORT: int = 3306
    MYSQL_ALOCREDIT_USER: Optional[str] = None
    MYSQL_ALOCREDIT_PASSWORD: Optional[str] = None
    MYSQL_ALOCREDIT_DB: str = "alocreditprod"

    # Postgres PDS
    POSTGRES_PDS_HOST: Optional[str] = None
    POSTGRES_PDS_PORT: int = 5432
    POSTGRES_PDS_USER: Optional[str] = None
    POSTGRES_PDS_PASSWORD: Optional[str] = None
    POSTGRES_PDS_DB: Optional[str] = None

    # SMTP
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    SMTP_FROM: Optional[str] = None
    SMTP_USE_TLS: bool = True

    # ------------------------------------------------------------------
    # Validators: en producción rechazamos placeholders inseguros.
    # En development se aceptan (con warning) para no bloquear devs.
    # ------------------------------------------------------------------

    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def _jwt_not_placeholder(cls, v: str) -> str:
        if v in _INSECURE_JWT_DEFAULTS:
            raise ValueError(
                "JWT_SECRET_KEY tiene valor placeholder. Generar con: "
                "python -c 'import secrets; print(secrets.token_hex(32))'"
            )
        if len(v) < 32:
            raise ValueError("JWT_SECRET_KEY debe tener al menos 32 caracteres")
        return v

    @field_validator("DATABASE_URL")
    @classmethod
    def _db_not_placeholder(cls, v: str) -> str:
        if v in _INSECURE_DB_DEFAULTS:
            raise ValueError("DATABASE_URL tiene valor placeholder; configurar uno real")
        return v

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @property
    def allowed_origins_list(self) -> List[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    @property
    def allowed_hosts_list(self) -> List[str]:
        hosts = [h.strip() for h in self.ALLOWED_HOSTS.split(",") if h.strip()]
        return hosts or ["*"]

    @property
    def is_production(self) -> bool:
        return self.ENV.lower() in ("production", "prod")

    @property
    def has_insecure_admin_password(self) -> bool:
        return self.ADMIN_INITIAL_PASSWORD in _INSECURE_ADMIN_DEFAULTS

    @property
    def mysql_url(self) -> Optional[str]:
        if not all([self.MYSQL_ALOCREDIT_HOST, self.MYSQL_ALOCREDIT_USER, self.MYSQL_ALOCREDIT_PASSWORD]):
            return None
        return (
            f"mysql+pymysql://{self.MYSQL_ALOCREDIT_USER}:{self.MYSQL_ALOCREDIT_PASSWORD}"
            f"@{self.MYSQL_ALOCREDIT_HOST}:{self.MYSQL_ALOCREDIT_PORT}/{self.MYSQL_ALOCREDIT_DB}"
        )

    @property
    def postgres_pds_url(self) -> Optional[str]:
        if not all([self.POSTGRES_PDS_HOST, self.POSTGRES_PDS_USER, self.POSTGRES_PDS_PASSWORD, self.POSTGRES_PDS_DB]):
            return None
        return (
            f"postgresql://{self.POSTGRES_PDS_USER}:{self.POSTGRES_PDS_PASSWORD}"
            f"@{self.POSTGRES_PDS_HOST}:{self.POSTGRES_PDS_PORT}/{self.POSTGRES_PDS_DB}"
        )


settings = Settings()

engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
