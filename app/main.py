from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.concurrency import asynccontextmanager
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from admin import create_admin
from api.v1 import router as v1_router
from core.config_logger import logger
from db.session import async_session_factory, engine
from exceptions.regions import RegionDataLoadError
from exceptions.repositories import RegionRepositoryError
from repositories.regions import RegionRepository
from services.regions import RegionService
from utils.check_db import check_db_connection


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Функция управления жизненным циклом приложения."""
    logger.info("🚀 Запуск приложения...")
    try:
        try:
            async with async_session_factory() as db_session:
                await check_db_connection(db_session=db_session)
                region_service = RegionService(RegionRepository(db_session=db_session))
                await region_service.initialize_region_data()
        except (RegionRepositoryError, RegionDataLoadError, RuntimeError) as error:
            logger.critical("❌ Критическая ошибка запуска приложения: %s", error)
            raise

        logger.info("✅ Приложение успешно запущено.")
        yield
    finally:
        await engine.dispose()
        logger.info("🛑 Ресурсы приложения закрыты.")


app = FastAPI(lifespan=lifespan)

app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
create_admin(app=app, engine=engine)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """
    Перехватывает ошибки валидации Pydantic, логирует их и возвращает
    стандартный ответ 422.
    """
    error_types = [error["type"] for error in exc.errors()]
    logger.warning(
        "⚠️ Ошибка валидации запроса: %s %s. Типы: %s",
        request.method,
        getattr(request.scope.get("route"), "path", "<неизвестный маршрут>"),
        error_types,
    )
    return await request_validation_exception_handler(request, exc)


app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.include_router(v1_router, prefix='/api/v1')
