from datetime import datetime

from sqlalchemy import DateTime, Index, Text, UniqueConstraint, literal_column
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from .base_vacancy import BaseVacancy


class Vacancies(BaseVacancy):
    """
    Модель для хранения информации о вакансиях,
    """

    __tablename__ = 'vacancies'

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        doc='Метка времени обновления выдачи по локации.',
        comment='Дата последнего обновления списка вакансий по локации'
    )

    __table_args__ = (
        UniqueConstraint(
            'vacancy_id', 'location', name='unique_vacancies_vacancy_id__location'),
        Index('ix_vacancies_location_updated_at', 'location', 'updated_at'),
    )

    def __repr__(self) -> str:
        return (
            f"<Vacancies(id={self.id}, vacancy_id='{self.vacancy_id}', "
            f"name='{self.vacancy_name}', source='{self.vacancy_source}')>"
        )


VACANCY_SEARCH_CONFIG = literal_column("'russian'::regconfig")
VACANCY_SEARCH_TITLE = func.lower(
    func.translate(
        func.coalesce(Vacancies.vacancy_name, literal_column("''")),
        literal_column("'ёЁ'"), literal_column("'еЕ'"),
    ),
    type_=Text(),
)
VACANCY_SEARCH_DESCRIPTION = func.lower(
    func.translate(
        func.regexp_replace(
            func.regexp_replace(
                func.regexp_replace(
                    func.coalesce(Vacancies.description, literal_column("''")),
                    literal_column("'</?highlighttext>'"), literal_column("''"), literal_column("'gi'"),
                ),
                literal_column("'<[/!]?[A-Za-z][^>]*>'"), literal_column("' '"), literal_column("'g'"),
            ),
            literal_column("'&nbsp;|&#160;|&#x0*a0;|\u00a0'"), literal_column("' '"), literal_column("'gi'"),
        ),
        literal_column("'ёЁ'"), literal_column("'еЕ'"),
    ),
    type_=Text(),
)
VACANCY_TITLE_VECTOR = func.to_tsvector(VACANCY_SEARCH_CONFIG, VACANCY_SEARCH_TITLE)
VACANCY_SEARCH_VECTOR = func.setweight(VACANCY_TITLE_VECTOR, literal_column("'A'")).op(
    "||", return_type=TSVECTOR(),
)(
    func.setweight(
        func.to_tsvector(VACANCY_SEARCH_CONFIG, VACANCY_SEARCH_DESCRIPTION), literal_column("'D'"),
    ),
)

Vacancies.__table__.append_constraint(
    Index(
        "ix_vacancies_keyword_fts", VACANCY_SEARCH_VECTOR,
        postgresql_using="gin", postgresql_with={"fastupdate": "off"},
    )
)
Vacancies.__table__.append_constraint(
    Index(
        "ix_vacancies_title_trgm", VACANCY_SEARCH_TITLE.label("normalized_title"),
        postgresql_using="gin", postgresql_ops={"normalized_title": "gin_trgm_ops"},
        postgresql_with={"fastupdate": "off"},
    )
)
