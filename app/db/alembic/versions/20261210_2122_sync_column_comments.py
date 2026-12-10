"""Синхронизация комментариев колонок с ORM-моделями."""

from alembic import op

revision = 'fb1459f27bab'
down_revision = 'a7b8c9d0e1f2'
branch_labels = None
depends_on = None

# Для каждой колонки указаны прежний и новый комментарии.
COLUMN_COMMENTS = {
    'api_keys': {
        'hashed_key': (
            'Односторонний хэш API-ключа (например, SHA-256), хранимый в базе данных.',
            'Односторонний bcrypt-хеш полного API-ключа.',
        ),
    },
    'favorite_events': {
        'id': (None, 'Уникальный идентификатор события.'),
        'user_id': (None, 'ID пользователя (Telegram ID, email и т.д.).'),
        'vacancy_id': (None, 'ID вакансии на сайте-источнике.'),
        'action': (None, 'Действие: "add" — добавлено в избранное, "remove" — удалено.'),
        'vacancy_name': (None, 'Название вакансии.'),
        'employer_name': (None, 'Название работодателя.'),
        'vacancy_source': (None, 'Источник вакансии: hh.ru или trudvsem.ru.'),
        'location': (None, 'Город / населённый пункт вакансии.'),
        'category': (None, 'Категория вакансии.'),
        'salary': (None, 'Информация о зарплате.'),
        'description': (None, 'Полное описание вакансии на момент добавления в избранное.'),
        'created_at': (None, 'Дата и время события.'),
    },
    'favorite_vacancies': {
        'updated_at': (None, 'Дата последнего обновления данных вакансии из источника'),
        'work_format': (
            'Формат выполнения работы',
            'Формат выполнения работы (например, "Офис", "Разъездной", "Удалённо")',
        ),
        'requirements': (
            'Конкретные требования к кандидату',
            'Конкретные требования к кандидату: навыки, знания, компетенции',
        ),
        'social_protected': (
            'Признак вакансии для социально защищённых категорий',
            'Признак вакансии для социально защищённых категорий граждан',
        ),
    },
    'federal_districts': {
        'id': (None, 'Уникальный идентификатор федерального округа.'),
        'name': (None, 'Наименование федерального округа РФ.'),
        'code': (None, 'Код округа в справочнике регионов.'),
    },
    'regions': {
        'id': (None, 'Уникальный идентификатор региона.'),
    },
    'search_events': {
        'id': (None, 'Уникальный идентификатор события поиска.'),
        'location': (None, 'Населённый пункт, по которому выполнялся поиск.'),
        'region_name': (None, 'Полное название региона.'),
        'region_code': (None, 'Код региона по классификатору trudvsem.ru.'),
        'count_hh': (None, 'Количество вакансий, полученных из hh.ru.'),
        'count_tv': (None, 'Количество вакансий, полученных из trudvsem.ru.'),
        'total_count': (None, 'Общее количество сохранённых вакансий.'),
        'error_hh': (None, 'Флаг ошибки при запросе к hh.ru.'),
        'error_tv': (None, 'Флаг ошибки при запросе к trudvsem.ru.'),
        'created_at': (None, 'Дата и время события поиска.'),
    },
    'vacancies': {
        'updated_at': (None, 'Дата последнего обновления списка вакансий по локации'),
        'work_format': (
            'Формат выполнения работы',
            'Формат выполнения работы (например, "Офис", "Разъездной", "Удалённо")',
        ),
        'requirements': (
            'Конкретные требования к кандидату',
            'Конкретные требования к кандидату: навыки, знания, компетенции',
        ),
        'social_protected': (
            'Признак вакансии для социально защищённых категорий',
            'Признак вакансии для социально защищённых категорий граждан',
        ),
    },
}


def upgrade() -> None:
    for table, columns in COLUMN_COMMENTS.items():
        for column, (old_comment, new_comment) in columns.items():
            op.alter_column(table, column, existing_comment=old_comment, comment=new_comment)


def downgrade() -> None:
    for table, columns in COLUMN_COMMENTS.items():
        for column, (old_comment, new_comment) in columns.items():
            op.alter_column(table, column, existing_comment=new_comment, comment=old_comment)
