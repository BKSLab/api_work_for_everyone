import logging
from datetime import datetime

from sqlalchemy import Result, delete, func, insert, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from db.models.vacancies import Vacancies
from exceptions.repositories import VacanciesRepositoryError

logger = logging.getLogger(__name__)


class VacanciesRepository:
    """Репозиторий для работы с вакансиями в базе данных."""

    SAVE_BATCH_SIZE = 1000

    def __init__(self, db_session: AsyncSession):
        self.db_session = db_session

    async def replace_vacancies_by_location(self, location: str, vacancies: list[dict]) -> None:
        """Атомарно заменяет выдачу для локации, включая пустую выдачу.

        Args:
            location: Населённый пункт.
            vacancies: Новые данные вакансий для этого населённого пункта.

        Raises:
            VacanciesRepositoryError: Если выдачу не удалось сохранить.
        """
        total = len(vacancies)
        total_batches = (total + self.SAVE_BATCH_SIZE - 1) // self.SAVE_BATCH_SIZE
        try:
            # Блокируем обновления даже для локаций, у которых пока нет строк.
            await self.db_session.execute(
                select(func.pg_advisory_xact_lock(func.hashtext(Vacancies.__tablename__), func.hashtext(location)))
            )
            await self.db_session.execute(delete(Vacancies).where(Vacancies.location == location))

            # Транзакция могла начаться до сетевых запросов, поэтому берём время записи.
            updated_at = func.statement_timestamp()
            for i in range(0, total, self.SAVE_BATCH_SIZE):
                batch = vacancies[i:i + self.SAVE_BATCH_SIZE]
                batch_num = i // self.SAVE_BATCH_SIZE + 1
                logger.info(
                    "💾 Батч #%d/%d: сохраняем вакансии %d–%d.",
                    batch_num, total_batches, i + 1, i + len(batch),
                )
                try:
                    stmt = insert(Vacancies).values([
                        {**vacancy, "updated_at": updated_at} for vacancy in batch
                    ])
                    await self.db_session.execute(statement=stmt)
                except SQLAlchemyError as error:
                    logger.error(
                        "❌ Не удалось сохранить батч вакансий %d/%d. Населённый пункт: %s.",
                        batch_num, total_batches, location,
                    )
                    raise VacanciesRepositoryError(
                        error_details=f"Ошибка при сохранении батча #{batch_num}."
                    ) from error

            await self.db_session.commit()
        except VacanciesRepositoryError:
            await self.db_session.rollback()
            raise
        except SQLAlchemyError as error:
            await self.db_session.rollback()
            raise VacanciesRepositoryError(
                error_details=f"Ошибка при обновлении вакансий. Населённый пункт: {location}."
            ) from error

        logger.info("✅ Вакансии обновлены. Населённый пункт: %s, записей: %d.", location, total)

    @staticmethod
    def _vacancy_filters(location: str, keyword: str | None, source: str | None) -> list[ColumnElement[bool]]:
        """Возвращает общие фильтры выдачи и её счётчиков."""
        filters = [Vacancies.location == location]
        if source:
            filters.append(Vacancies.vacancy_source == source)
        if keyword:
            pattern = f"%{keyword}%"
            filters.append(or_(Vacancies.vacancy_name.ilike(pattern), Vacancies.description.ilike(pattern)))
        return filters

    async def get_vacancies(
        self,
        location: str,
        page: int,
        page_size: int,
        keyword: str | None = None,
        source: str | None = None,
    ) -> list[Vacancies]:
        """Возвращает список вакансий в указанном населенном пункте."""
        try:
            stmt = (
                select(Vacancies)
                .where(*self._vacancy_filters(location, keyword, source))
                .order_by(Vacancies.id)
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
            result: Result = await self.db_session.execute(statement=stmt)
            vacancies: list[Vacancies] = result.scalars().all()
            return vacancies
        except SQLAlchemyError as error:
            await self.db_session.rollback()
            raise VacanciesRepositoryError(
                error_details=f"Ошибка при получении вакансий. Населённый пункт: {location}."
            ) from error

    async def get_vacancy_by_id(self, vacancy_id: str) -> Vacancies | None:
        """Возвращает вакансию по vacancy_id."""
        try:
            stmt = (
                select(Vacancies)
                .where(Vacancies.vacancy_id == vacancy_id)
            )
            result: Result = await self.db_session.execute(statement=stmt)
            vacancies = result.scalars().all()

            if not vacancies:
                return None

            if len(vacancies) > 1:
                logger.warning(
                    "⚠️ Найдено несколько вакансий с vacancy_id=%s. "
                    "Количество: %s. Возвращается первая запись.",
                    vacancy_id, len(vacancies)
                )

            return vacancies[0]
        except SQLAlchemyError as error:
            await self.db_session.rollback()
            raise VacanciesRepositoryError(
                error_details=f"Ошибка при получении вакансии. ID вакансии: {vacancy_id}."
            ) from error

    async def get_count_vacancies_by_source(
        self,
        location: str,
        keyword: str | None = None,
        source: str | None = None,
    ) -> dict[str, int]:
        """Возвращает количество вакансий по источникам с учётом фильтров."""
        try:
            stmt = (
                select(Vacancies.vacancy_source, func.count())
                .where(*self._vacancy_filters(location, keyword, source))
                .group_by(Vacancies.vacancy_source)
            )
            result: Result = await self.db_session.execute(statement=stmt)
            return {row[0]: row[1] for row in result.all()}
        except SQLAlchemyError as error:
            await self.db_session.rollback()
            raise VacanciesRepositoryError(
                error_details=f"Ошибка при подсчёте вакансий по источникам. Населённый пункт: {location}."
            ) from error

    async def get_last_updated_at(self, location: str) -> datetime | None:
        """Возвращает время последнего обновления вакансий по локации."""
        try:
            stmt = select(func.max(Vacancies.updated_at)).where(Vacancies.location == location)
            result: Result = await self.db_session.execute(statement=stmt)
            return result.scalar_one_or_none()
        except SQLAlchemyError as error:
            await self.db_session.rollback()
            raise VacanciesRepositoryError(
                error_details=f"Ошибка при получении времени обновления вакансий. Населённый пункт: {location}."
            ) from error
