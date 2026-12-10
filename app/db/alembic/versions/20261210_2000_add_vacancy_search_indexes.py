"""Индексы полнотекстового поиска вакансий и поиска по похожим названиям."""

from alembic import op
from sqlalchemy import text

revision = 'b87d2c49a0e3'
down_revision = 'fb1459f27bab'
branch_labels = None
depends_on = None

NORMALIZED_TITLE = "lower(translate(coalesce(vacancy_name, ''), 'ёЁ', 'еЕ'))"
NORMALIZED_DESCRIPTION = (
    "lower(translate(regexp_replace(regexp_replace(regexp_replace(coalesce(description, ''), "
    "'</?highlighttext>', '', 'gi'), '<[/!]?[A-Za-z][^>]*>', ' ', 'g'), "
    "'&nbsp;|&#160;|&#x0*a0;|\u00a0', ' ', 'gi'), 'ёЁ', 'еЕ'))"
)
SEARCH_VECTOR = (
    f"setweight(to_tsvector('russian'::regconfig, {NORMALIZED_TITLE}), 'A') || "
    f"setweight(to_tsvector('russian'::regconfig, {NORMALIZED_DESCRIPTION}), 'D')"
)


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS pg_trgm')
    # Поиск идёт сразу после пакетного обновления вакансий.
    op.create_index(
        'ix_vacancies_keyword_fts', 'vacancies', [text(f'({SEARCH_VECTOR})')],
        postgresql_using='gin', postgresql_with={'fastupdate': 'off'},
    )
    op.create_index(
        'ix_vacancies_title_trgm', 'vacancies', [text(f'{NORMALIZED_TITLE} gin_trgm_ops')],
        postgresql_using='gin', postgresql_with={'fastupdate': 'off'},
    )


def downgrade() -> None:
    op.drop_index('ix_vacancies_title_trgm', table_name='vacancies')
    op.drop_index('ix_vacancies_keyword_fts', table_name='vacancies')
    # Расширение может использоваться другими индексами базы.
