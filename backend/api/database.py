import os
import logging
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

logger = logging.getLogger(__name__)

# -----------------------------
# DATABASE URL & PRODUCTION VALIDATION
# -----------------------------
ENVIRONMENT = os.getenv("ENVIRONMENT", "development").lower()
RAW_DATABASE_URL = os.getenv("SUPABASE_DATABASE_URL") or os.getenv("DATABASE_URL")

# Fail-fast check: Prevent silent SQLite fallback on ephemeral cloud platforms (Render, Railway, etc.)
if ENVIRONMENT == "production":
    if not RAW_DATABASE_URL or RAW_DATABASE_URL.startswith("sqlite"):
        raise RuntimeError(
            "CRITICAL DATABASE CONFIGURATION ERROR: "
            "Production environment detected, but neither SUPABASE_DATABASE_URL nor DATABASE_URL is set. "
            "Running SQLite in production is strictly prohibited to prevent catastrophic data loss across container redeployments."
        )

DATABASE_URL = RAW_DATABASE_URL or "sqlite:///./instance/app.db"
if DATABASE_URL.startswith("sqlite"):
    logger.info("Using local SQLite database: %s", DATABASE_URL)

# Fix old postgres:// format
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace(
        "postgres://",
        "postgresql://",
        1
    )

# Handle PostgreSQL driver compatibility (psycopg v3 vs psycopg2)
if DATABASE_URL.startswith("postgresql://"):
    try:
        import psycopg  # noqa: F401
    except ImportError:
        try:
            import psycopg2  # noqa: F401
            DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)
        except ImportError:
            pass
elif DATABASE_URL.startswith("postgresql+psycopg://"):
    try:
        import psycopg  # noqa: F401
    except ImportError:
        try:
            import psycopg2  # noqa: F401
            DATABASE_URL = DATABASE_URL.replace("postgresql+psycopg://", "postgresql+psycopg2://", 1)
        except ImportError:
            pass

# -----------------------------
# ENGINE
# -----------------------------
if DATABASE_URL.startswith("sqlite"):
    if "instance" in DATABASE_URL:
        os.makedirs("instance", exist_ok=True)
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False}
    )
else:
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_size=5,
        max_overflow=10,
        echo=False
    )

# -----------------------------
# SESSION
# -----------------------------
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

# -----------------------------
# BASE
# -----------------------------
Base = declarative_base()

# -----------------------------
# DATABASE DEPENDENCY
# -----------------------------
def get_db():
    db = SessionLocal()
    try:
        yield db
    except Exception as exc:
        db.rollback()
        logger.exception("Database session error occurred; rolled back transaction: %s", exc)
        raise
    finally:
        db.close()