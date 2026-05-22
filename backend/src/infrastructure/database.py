from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # App DB (Postgres local)
    DATABASE_URL: str = "postgresql://admin:adminpassword@localhost:5432/conciliaciones"

    # JWT / Auth
    JWT_SECRET_KEY: str = "CHANGE-ME-IN-PRODUCTION-USE-OPENSSL-RAND-HEX-32"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    PASSWORD_MIN_LENGTH: int = 8

    # Bootstrap admin
    ADMIN_EMAIL: str = "admin@alocredit.co"
    ADMIN_INITIAL_PASSWORD: str = "ChangeMe!2026"
    ADMIN_FULL_NAME: str = "Administrador"

    # MySQL alocreditprod (Colombia) - PHONE + TWIST 1.0
    MYSQL_ALOCREDIT_HOST: Optional[str] = None
    MYSQL_ALOCREDIT_PORT: int = 3306
    MYSQL_ALOCREDIT_USER: Optional[str] = None
    MYSQL_ALOCREDIT_PASSWORD: Optional[str] = None
    MYSQL_ALOCREDIT_DB: str = "alocreditprod"

    # Postgres PDS - TW 2.0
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

    # Upload directory
    UPLOAD_DIR: str = "/app/data/uploads"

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
