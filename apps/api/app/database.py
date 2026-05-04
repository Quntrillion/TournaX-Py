from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from typing import AsyncGenerator
from app.config import settings
import logging

logger = logging.getLogger(__name__)


def _build_db_url(url: str) -> str:
    if not url:
        return ""
    from urllib.parse import urlparse, urlunparse, urlencode, parse_qs

    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)

    parsed = urlparse(url)
    qs = parse_qs(parsed.query, keep_blank_values=True)

    # asyncpg doesn't accept sslmode — strip it; ssl=True/False is handled via connect_args
    qs.pop("sslmode", None)
    qs.pop("ssl", None)

    new_query = "&".join(f"{k}={v[0]}" for k, v in qs.items())
    new_parsed = parsed._replace(query=new_query)
    return urlunparse(new_parsed)


def _get_connect_args(url: str) -> dict:
    from urllib.parse import urlparse, parse_qs
    parsed = urlparse(url)
    qs = parse_qs(parsed.query, keep_blank_values=True)
    sslmode = qs.get("sslmode", [""])[0]
    if sslmode and sslmode != "disable":
        return {"ssl": True}
    return {}


_raw_url = settings.DATABASE_URL or ""
_db_url = _build_db_url(_raw_url)
_connect_args = _get_connect_args(_raw_url)

if _db_url:
    engine = create_async_engine(
        _db_url,
        echo=False,
        pool_size=10,
        max_overflow=20,
        pool_pre_ping=True,
        connect_args=_connect_args,
    )
else:
    engine = None  # type: ignore[assignment]

AsyncSessionLocal = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
) if engine else None  # type: ignore[assignment]


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    if not AsyncSessionLocal:
        raise RuntimeError("DATABASE_URL is not configured")
    async with AsyncSessionLocal() as session:
        yield session


async def init_db():
    if not engine:
        logger.warning("DATABASE_URL not set — skipping database initialization")
        return
    from app.models import Base
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Database tables created/verified")
    except Exception as e:
        logger.error(f"Database initialization failed: {e}")
        raise
