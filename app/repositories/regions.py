import logging

from sqlalchemy import Result, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from db.models.federal_districts import FederalDistricts
from db.models.regions import Region
from exceptions.repositories import RegionRepositoryError

logger = logging.getLogger(__name__)


class RegionRepository:
    """Репозиторий для работы с регионами в базе данных."""

    def __init__(self, db_session: AsyncSession):
        self.db_session = db_session

    async def get_regions_all_data(self) -> list[Region]:
        """Возвращает полный список регионов."""
        try:
            data = select(Region)
            result: Result = await self.db_session.execute(statement=data)
            regions: list[Region] = result.scalars().all()
            return regions
        except SQLAlchemyError as error:
            await self.db_session.rollback()
            raise RegionRepositoryError(
                error_details="Ошибка при получении списка регионов."
            ) from error

    async def get_federal_districts_all_data(self) -> list[FederalDistricts]:
        """Возвращает полный список федеральных округов."""
        try:
            data = select(FederalDistricts)
            result: Result = await self.db_session.execute(statement=data)
            regions: list[FederalDistricts] = result.scalars().all()
            return regions
        except SQLAlchemyError as error:
            await self.db_session.rollback()
            raise RegionRepositoryError(
                error_details="Ошибка при получении списка федеральных округов."
            ) from error

    async def get_regions_all_in_fed_dist(self, fd_code: str) -> list[Region]:
        """Возвращает список регионов в федеральном округе."""
        try:
            data = select(Region).where(
                Region.federal_district_code == fd_code
            )
            result: Result = await self.db_session.execute(statement=data)
            regions: list[Region] = result.scalars().all()
            return regions
        except SQLAlchemyError as error:
            await self.db_session.rollback()
            raise RegionRepositoryError(
                error_details=(
                    f"Ошибка при получении регионов федерального округа. "
                    f"Код округа: {fd_code}."
                )
            ) from error

    async def get_region_data(self, region_code_tv: str) -> Region | None:
        """Возвращает данные одного региона."""
        try:
            data = select(Region).where(
                Region.code_tv == region_code_tv
            )
            result: Result = await self.db_session.execute(statement=data)
            regions: Region | None = result.scalars().one_or_none()
            return regions
        except SQLAlchemyError as error:
            await self.db_session.rollback()
            raise RegionRepositoryError(
                error_details=f"Ошибка при получении данных региона. Код региона: {region_code_tv}."
            ) from error

    async def add_regions_data(self, region_data: list[dict]) -> None:
        """Добавляет недостающие регионы при старте приложения."""
        if not region_data:
            return

        try:
            data = insert(Region).values(region_data).on_conflict_do_nothing()
            await self.db_session.execute(statement=data)
            await self.db_session.commit()
            logger.info("💾 Загрузка справочника регионов завершена.")
        except SQLAlchemyError as error:
            await self.db_session.rollback()
            raise RegionRepositoryError(
                error_details="Ошибка при сохранении регионов в базу данных."
            ) from error

    async def add_federal_districts_data(self, federal_districts_data: list[dict]) -> None:
        """Добавляет недостающие федеральные округа при старте приложения."""
        if not federal_districts_data:
            return

        try:
            data = insert(FederalDistricts).values(federal_districts_data).on_conflict_do_nothing()
            await self.db_session.execute(statement=data)
            await self.db_session.commit()
            logger.info("💾 Загрузка справочника федеральных округов завершена.")
        except SQLAlchemyError as error:
            await self.db_session.rollback()
            raise RegionRepositoryError(
                error_details="Ошибка при сохранении федеральных округов в базу данных."
            ) from error
