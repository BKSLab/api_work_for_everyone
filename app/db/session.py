from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from core.settings import get_settings

settings = get_settings().db

engine = create_async_engine(
    url=settings.url_connect,
    pool_size=settings.postgres_pool_size,
    max_overflow=settings.postgres_max_overflow,
    pool_timeout=settings.postgres_pool_timeout,
    pool_pre_ping=True,
    pool_recycle=settings.postgres_pool_recycle,
)

async_session_factory = async_sessionmaker(
    engine, expire_on_commit=False
)
