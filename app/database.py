from datetime import datetime, timezone
import uuid

from dotenv import load_dotenv
from pydantic_settings import BaseSettings
from sqlalchemy import JSON, Text, Uuid, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Mapped, declarative_base, mapped_column

load_dotenv()


class Settings(BaseSettings):
    # Local SQLite works out of the box; swap to postgresql+asyncpg:// in production
    DATABASE_URL: str = "sqlite+aiosqlite:///./datapi.db"
    VERBOSE: bool = False
    DEBUG_MODE: bool = False

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()

engine = create_async_engine(settings.DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
Base = declarative_base()


class FetcherMetadata(Base):
    """Tracks the current operational health and latest verified state of each fetcher."""

    __tablename__ = "fetcher_metadata"

    path: Mapped[str] = mapped_column(primary_key=True, index=True)
    last_updated_time: Mapped[datetime] = mapped_column(nullable=True)
    last_success_time: Mapped[datetime] = mapped_column(nullable=True)
    last_update_success: Mapped[bool] = mapped_column(default=False)
    last_error: Mapped[str] = mapped_column(Text, nullable=True)
    effective_date: Mapped[str] = mapped_column(nullable=True)
    content_hash: Mapped[str] = mapped_column(nullable=True)


class DataHistory(Base):
    """Append-only history of validated snapshots (only written when payload changes)."""

    __tablename__ = "data_history"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    path: Mapped[str] = mapped_column(index=True)
    data: Mapped[dict] = mapped_column(JSON)
    timestamp: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc))


async def _migrate_sqlite_columns(conn):
    """Add new FetcherMetadata columns safely when upgrading an existing local SQLite DB."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return

    res = await conn.execute(text("PRAGMA table_info(fetcher_metadata)"))
    existing_cols = {row[1] for row in res.fetchall()}
    migrations = {
        "last_success_time": "DATETIME",
        "last_error": "TEXT",
        "effective_date": "VARCHAR",
        "content_hash": "VARCHAR",
    }
    for col, col_type in migrations.items():
        if col not in existing_cols:
            await conn.execute(text(f"ALTER TABLE fetcher_metadata ADD COLUMN {col} {col_type}"))


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await _migrate_sqlite_columns(conn)


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session
