from collections.abc import AsyncIterator
from os import getenv

import pytest
import pytest_asyncio
from sqlalchemy import insert
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.schema import CreateTable

from db.models.vacancies import Vacancies
from repositories.vacancies import VacanciesRepository

HH = 'hh.ru'
TV = 'trudvsem.ru'
LOCATION = 'Самара'
OTHER_LOCATION = 'Казань'


@pytest_asyncio.fixture
async def repository() -> AsyncIterator[VacanciesRepository]:
    dsn = getenv('WFO_SEARCH_TEST_DSN')
    if not dsn:
        pytest.skip('WFO_SEARCH_TEST_DSN must point to a PostgreSQL database with Unicode locale and pg_trgm')

    url = make_url(dsn)
    if url.get_backend_name() not in ('postgresql', 'postgres'):
        pytest.fail('WFO_SEARCH_TEST_DSN must point to PostgreSQL')

    engine = create_async_engine(url.set(drivername='postgresql+asyncpg'))
    try:
        async with engine.connect() as connection:
            # A session-local table shadows vacancies on this connection.
            ddl = str(CreateTable(Vacancies.__table__).compile(dialect=connection.dialect))
            await connection.exec_driver_sql(ddl.replace('CREATE TABLE', 'CREATE TEMPORARY TABLE', 1))
            await connection.exec_driver_sql(
                "SELECT set_config('search_path', 'pg_temp, ' || current_setting('search_path'), true)"
            )
            async with AsyncSession(bind=connection) as session:
                yield VacanciesRepository(session)
    finally:
        await engine.dispose()


def vacancy(
    vacancy_id: int,
    name: str,
    *,
    description: str = '',
    source: str = HH,
    location: str = LOCATION,
) -> dict[str, int | str]:
    return {
        'id': vacancy_id,
        'vacancy_id': f'test-{vacancy_id}',
        'vacancy_name': name,
        'description': description,
        'vacancy_source': source,
        'location': location,
        'salary': '',
        'vacancy_url': '',
        'employer_name': '',
        'employer_location': '',
        'employer_phone': '',
        'employer_code': '',
        'employment': '',
        'schedule': '',
        'experience_required': '',
        'category': '',
    }


@pytest.mark.asyncio
async def test_search_ranks_russian_title_matches_and_paginates_stably(repository: VacanciesRepository):
    await repository.db_session.execute(insert(Vacancies), [
        vacancy(1, 'Инженер', description='Работа с разработчиками', source=TV),
        vacancy(3, 'Разработчик'),
        vacancy(2, 'Разработчик'),
        vacancy(4, 'Бухгалтер'),
        vacancy(5, 'Курьер', description='Получение документов в отделе бух'),
    ])

    for page, expected_ids in [(1, [2]), (2, [3]), (3, [1]), (4, [])]:
        rows, counts = await repository.get_vacancies_page(LOCATION, page, 1, keyword='разработчиком')

        assert [row.id for row in rows] == expected_ids
        assert counts == {HH: 2, TV: 1}

    rows, counts = await repository.get_vacancies_page(LOCATION, 1, 10, keyword='бух')
    assert [row.id for row in rows] == [4, 5]
    assert counts == {HH: 2}


@pytest.mark.asyncio
async def test_search_preserves_literal_phrase_and_special_token(repository: VacanciesRepository):
    await repository.db_session.execute(insert(Vacancies), [
        vacancy(1, 'Разработчик C++17', description='Можно устроиться без <highlighttext>опыта</highlighttext>'),
        vacancy(2, 'Разработчик C', description='Требуется опыт'),
        vacancy(3, 'Разработчик C#', description='Без наставника, требуется не менее года опыта'),
        vacancy(4, 'Инженер', description='Используем C++. Можно без&nbsp;опыта', source=TV),
        vacancy(5, 'Разработчик C++Builder', description='Сайт example.net'),
        vacancy(6, 'Разработчик 1C'),
        vacancy(7, 'Инженер .NET'),
    ])

    rows, counts = await repository.get_vacancies_page(LOCATION, 1, 10, keyword='без опыта')
    assert [row.id for row in rows] == [1, 4]
    assert counts == {HH: 1, TV: 1}

    rows, counts = await repository.get_vacancies_page(LOCATION, 1, 10, keyword='c++')
    assert {row.id for row in rows} == {1, 4}
    assert counts == {HH: 1, TV: 1}

    for query, expected_ids in (('1С-разработчики', [6]), ('.NET', [7]), ('« »', [])):
        rows, _ = await repository.get_vacancies_page(LOCATION, 1, 10, keyword=query)
        assert [row.id for row in rows] == expected_ids


@pytest.mark.asyncio
async def test_typo_fallback_respects_filters_and_requires_no_regular_matches(repository: VacanciesRepository):
    await repository.db_session.execute(insert(Vacancies), [
        vacancy(1, 'Программист'),
        vacancy(2, 'Програмист', source=TV),
        vacancy(3, 'Програмист', location=OTHER_LOCATION),
        vacancy(4, 'Бухгалтер'),
        vacancy(5, 'Кладовщик'),
    ])

    rows, counts = await repository.get_vacancies_page(LOCATION, 1, 10, keyword='програмист')
    assert [row.id for row in rows] == [2]
    assert counts == {TV: 1}

    rows, counts = await repository.get_vacancies_page(LOCATION, 1, 10, keyword='програмист', source=HH)
    assert [row.id for row in rows] == [1]
    assert counts == {HH: 1}

    rows, counts = await repository.get_vacancies_page(LOCATION, 1, 10, keyword='кладовшик')
    assert [row.id for row in rows] == [5]
    assert counts == {HH: 1}


@pytest.mark.asyncio
async def test_listing_without_keyword_preserves_id_order_and_source_counts(repository: VacanciesRepository):
    await repository.db_session.execute(insert(Vacancies), [
        vacancy(3, 'Инженер'),
        vacancy(2, 'Разработчик', source=TV),
        vacancy(1, 'Бухгалтер'),
        vacancy(4, 'Аналитик', location=OTHER_LOCATION),
    ])

    rows, counts = await repository.get_vacancies_page(LOCATION, 1, 10)
    assert [row.id for row in rows] == [1, 2, 3]
    assert counts == {HH: 2, TV: 1}

    rows, counts = await repository.get_vacancies_page(LOCATION, 3, 1, source=HH)
    assert rows == []
    assert counts == {HH: 2}
