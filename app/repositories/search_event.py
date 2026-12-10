import logging

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models.search_event import SearchEvent

logger = logging.getLogger(__name__)


class SearchEventRepository:
    """Репозиторий для записи событий поиска вакансий."""

    def __init__(self, db_session: AsyncSession):
        self.db_session = db_session

    async def save_event(self, data: dict) -> None:
        """Сохраняет одно событие поиска. Не поднимает исключений — только логирует."""
        try:
            stmt = insert(SearchEvent).values(**data)
            await self.db_session.execute(stmt)
            await self.db_session.commit()
        except Exception as error:
            await self.db_session.rollback()
            logger.warning("⚠️ Не удалось сохранить событие поиска: %s.", type(error).__name__)

    async def get_last_error_flags(self, location: str) -> tuple[bool, bool]:
        """Возвращает флаги ошибок последнего события поиска по локации.

        При ошибке БД возвращает (False, False), чтобы не блокировать TTL-кэш.
        """
        try:
            stmt = (
                select(SearchEvent.error_hh, SearchEvent.error_tv)
                .where(SearchEvent.location == location)
                .order_by(SearchEvent.created_at.desc(), SearchEvent.id.desc())
                .limit(1)
            )
            result = await self.db_session.execute(stmt)
            row = result.one_or_none()
            if row is None:
                return False, False
            return row.error_hh, row.error_tv
        except Exception as error:
            await self.db_session.rollback()
            logger.warning("⚠️ Не удалось получить флаги ошибок последнего события поиска: %s.", type(error).__name__)
            return False, False
