from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class FederalDistricts(Base):
    """
    Модель для хранения информации о федеральных округах,
    """

    __tablename__ = 'federal_districts'

    id: Mapped[int] = mapped_column(
        primary_key=True,
        doc='Внутренний идентификатор федерального округа.',
        comment='Уникальный идентификатор федерального округа.',
    )
    name: Mapped[str] = mapped_column(
        String(length=100),
        unique=True,
        nullable=False,
        doc='Наименование федерального округа.',
        comment='Наименование федерального округа РФ.',
    )
    code: Mapped[str] = mapped_column(
        String(length=10),
        nullable=False,
        doc='Код федерального округа.',
        comment='Код округа в справочнике регионов.',
    )

    def __repr__(self) -> str:
        return f"<FederalDistricts(id={self.id}, name={self.name!r}, code={self.code!r})>"
