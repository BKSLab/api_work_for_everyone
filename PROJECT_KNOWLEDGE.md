# Память проекта «Работа для всех»

Документ описывает устройство API и условия для дальнейших изменений. Контракт сверяется с базовой ревизией `764a44f`. Инструкции для агента находятся в [AGENT.md](AGENT.md).

## Назначение и структура

«Работа для всех» — REST API поиска вакансий для людей с инвалидностью. Он агрегирует данные hh.ru и «Работы России» (trudvsem.ru), хранит результаты в PostgreSQL, ведёт избранное и готовит материалы для трудоустройства через ассистента «Вера».

Стек проекта — Python 3.12, FastAPI и Pydantic v2, асинхронный SQLAlchemy 2 и asyncpg, PostgreSQL 16, Alembic, HTTPX, Hypercorn, SQLAdmin, Docker Compose и Nginx.

| Что менять | Где искать |
| --- | --- |
| Запуск, обработка ошибок валидации, подключение админки и API | [app/main.py](app/main.py), [app/api/v1/__init__.py](app/api/v1/__init__.py) |
| HTTP-контракты и сборка зависимостей | [app/api/v1/endpoints/](app/api/v1/endpoints/), [app/schemas/](app/schemas/), [app/dependencies/](app/dependencies/) |
| Поиск, детали вакансий, избранное, сценарии «Веры» | [app/services/vacancies.py](app/services/vacancies.py) |
| HTTP-интеграции и нормализация данных | [app/clients/](app/clients/), [app/services/parsing_vacancies.py](app/services/parsing_vacancies.py) |
| Доступ к данным и схема БД | [app/repositories/](app/repositories/), [app/db/models/](app/db/models/), [app/db/alembic/versions/](app/db/alembic/versions/) |
| Ассистент, промпты, обезличивание | [app/services/vacancy_assistant.py](app/services/vacancy_assistant.py), [app/services/prompts/assistant_vera.py](app/services/prompts/assistant_vera.py), [app/clients/llm.py](app/clients/llm.py), [app/privacy/pii.py](app/privacy/pii.py) |
| Админка и аналитика | [app/admin/](app/admin/), [app/templates/sqladmin/](app/templates/sqladmin/), [app/static/admin-theme.css](app/static/admin-theme.css) |

Поток запроса проходит через роутер, сервис и далее в репозитории и клиенты источников. Роутеры переводят прикладные исключения из [app/exceptions/](app/exceptions/) в HTTP-ответы. FastAPI создаёт асинхронную сессию БД и HTTPX-клиент через зависимости запроса. Отдельный HTTP-клиент изолирует cookies между запросами API. При старте lifespan проверяет PostgreSQL и дозаполняет справочники регионов и округов из [JSON-файлов](app/utils/data_region/), при завершении освобождает пул БД.

## Публичный контракт

Пути в таблице указаны относительно `/api/v1`. Точный контракт задают роутеры и схемы. OpenAPI генерируется приложением и доступен через `/openapi.json` и `/docs`.

| Группа | Метод и путь | Вход и результат |
| --- | --- | --- |
| Справочники | `GET /federal-districts/list`, `GET /regions/list` | Списки округов и регионов |
| Справочники | `GET /regions/by-federal-districts` | Обязательный query-параметр `federal_district_code` |
| Вакансии | `POST /vacancies/search` | JSON с `region_code` и `location`. Ответ `201` со счётчиками и флагами ошибок по источникам |
| Вакансии | `GET /vacancies/list` | Обязателен `location`. Опциональны `page`, `page_size`, `keyword`, `source`, `user_id`. В ответе `total`, счётчики по источникам и `items` |
| Вакансии | `GET /vacancies/{vacancy_id}` | Детали, опциональный `user_id` в query |
| Избранное | `POST /favorites/add-vacancy`, `POST /favorites/delete-vacancy` | JSON с `vacancy_id` и `user_id`. Ответы `201` и `204` соответственно |
| Избранное | `GET /favorites/list` | Обязательный `user_id`, опциональные `page` и `page_size` |
| Избранное | `GET /favorites/{vacancy_id}` | Детали из избранного, опциональный `user_id` в query |
| Вера | `POST /assistant/cover-letter/{vacancy_id}`, `POST /assistant/resume-tips/{vacancy_id}` | Текст в поле `result`, опциональный `user_id` в query |
| Вера | `POST /assistant/cover-letter/questionnaire/{vacancy_id}`, `POST /assistant/resume-tips/questionnaire/{vacancy_id}` | Анкета с `questions_count` и `questions`. Вопрос включает `id`, `text`, `required`. Опциональный `user_id` в query |
| Вера | `POST /assistant/cover-letter/by-questionnaire/{vacancy_id}`, `POST /assistant/resume-tips/by-questionnaire/{vacancy_id}` | JSON с `answers` из объектов `{id, text, answer}`. Опциональный `user_id` в query. HTML-текст в `result` |
| Ключи | `GET /api-keys/list`, `POST /api-keys/create`, `POST /api-keys/deactivate` | Список, выдача и деактивация API-ключей по мастер-ключу |

Большинство маршрутов требуют `X-API-Key`, группа управления ключами требует `X-Master-Key`. API-ключ идентифицирует клиентское приложение. `user_id` — переданный клиентом внешний идентификатор. Для деталей избранного и «Веры» при пропущенном `user_id` репозиторий ищет запись по `vacancy_id` среди всех записей избранного. Для админки используются отдельный логин и пароль и подписанная сессия.

## Поиск и данные вакансий

1. `POST /vacancies/search` нормализует населённый пункт и по `region_code` находит регион с соответствующими кодами TV и HH.
2. Кэш поиска привязан к `location`. Для попадания нужны записи с `updated_at` в пределах часа и отсутствие флагов ошибок источников в последнем событии поиска по этой локации. Попадание в кэш тоже записывается в статистику.
3. При сборе два источника опрашиваются параллельно. HH получает регион, поисковый текст и метку доступности. TV запрашивается по региону с фильтром `social_protected`, населённый пункт фильтруется при разборе ответа. У обоих клиентов есть повторы первой и последующих страниц. HH ограничивает параллелизм последующих страниц семафором.
4. Парсер приводит выдачу к единому набору полей, нормализует текст и удаляет нулевые символы из строк. Сервис дедуплицирует результаты по `(vacancy_id, location)` и рассчитывает счётчики по источникам по уникальным записям. Значения `vacancy_source` — `hh.ru` и `trudvsem.ru`.
5. При сбое одного источника API возвращает частичный результат и флаги ошибок. При сбое обоих сервис прерывает обновление до записи в БД. Успешный или частичный сбор заменяет содержимое локации в `vacancies` одной транзакцией с блокировкой по локации. `search_events` записывается отдельной операцией аналитики.
6. `GET /vacancies/list` читает БД. `keyword` использует русский FTS по названию и описанию и ранжирует совпадения в названии выше. Фразы в кавычках и фразы с `без` или `не` проверяются буквально. Технические токены, например `1С` и `C++`, остаются обязательными для совпадения. При пустом результате FTS проверяются подстроки, затем похожие названия для коротких запросов обычными словами. Все варианты поиска работают в пределах `location`, `source` и общих фильтров репозитория. Страница и счётчики берутся одним SQL-запросом. Если указан `user_id`, флаг `is_favorite` заполняется одним запросом по ID вакансий страницы. Поиск описан в [app/repositories/vacancy_search.py](app/repositories/vacancy_search.py).
7. Детали вакансии сначала ищутся в БД по `vacancy_id`, затем сервис пробует обновить их из соответствующего источника. При обработанных ошибках внешнего источника возвращаются сохранённые данные. Для TV запрос деталей использует также `employer_code`.

В [app/schemas/vacancies.py](app/schemas/vacancies.py) основная схема — `VacancySchema`, в моделях общие поля задаёт [BaseVacancy](app/db/models/base_vacancy.py). Ключ кэша и замены выдачи — строка населённого пункта. Выбор деталей по одному `vacancy_id` при нескольких строках возвращает первую найденную. Для запросов с одной `AsyncSession` SQL выполняется последовательно.

## Избранное, ассистент и аналитика

- Избранное хранит отдельный снимок вакансии по уникальной паре `(user_id, vacancy_id)`. При добавлении сервис пытается сразу получить детали, при обработанных ошибках сохраняет имеющиеся данные. При чтении списка и деталей снимок живёт 24 часа. По истечении TTL сервис запрашивает внешние данные параллельно и записывает обновления последовательно. При недоступности источника возвращается снимок. Если внешняя вакансия исчезла, сохраняется статус `not_found`.
- Все шесть сценариев «Веры» начинают с получения вакансии из избранного. `VacanciesService` управляет сценарием и сохранением результата. `VacancyAiAssistant` отбирает поля вакансии и подставляет промпт. `LlmClient` обращается к OpenAI-совместимому API по `LLM_API_URL`. Модель задаётся `LLM_MODEL`, пример конфигурации указывает Polza.ai и `google/gemini-3.7-flash`.
- Клиент по умолчанию делает до трёх попыток с экспоненциальной задержкой. Он проверяет JSON анкет Pydantic-схемой. `LLM_JSON_MODE=true` дополнительно запрашивает у совместимого провайдера `response_format=json_object`. По умолчанию эта настройка выключена, чтобы сохранить формат запросов к текущему провайдеру. Для писем и советов API отдаёт HTML-текст. Параметры `reasoning_effort` и `include_reasoning` передаются клиенту из [фабрики](app/dependencies/clients.py).
- Перед HTTP-отправкой весь payload проходит локальное обезличивание в `LlmClient._send_request_to_llm`. Регулярные выражения, Yargy и Natasha распознают ФИО, email, телефоны, СНИЛС и паспортные данные. В одном запросе повторяющиеся значения получают одинаковые маркеры. В ответе маркеры заменяются нейтральными словами без восстановления исходных данных. Исходные ответы анкеты хранятся в PostgreSQL в `assistant_sessions.answers` и доступны в админке в рамках её текущего доступа.
- Админка на `/admin` показывает ключи, события поиска и избранного, сессии ассистента. Пользовательские представления находятся на `/admin/user-favorites` и `/admin/stats`. При изменении представлений учитывай, что ответы соискателей и HTML от LLM поступают извне.

| Таблица | Роль |
| --- | --- |
| `vacancies` | Временная выдача поиска, уникальность `(vacancy_id, location)`, время обновления для TTL |
| `favorite_vacancies` | Снимки избранного, уникальность `(user_id, vacancy_id)`, отдельное время обновления |
| `search_events` | Счётчики и флаги ошибок по источникам, используются админкой и TTL поиска |
| `favorite_events` | История добавлений и удалений со снимками части полей вакансий для аналитики |
| `assistant_sessions` | Тип вызова, исходные поля вакансии, опциональные ответы в JSONB, результат и модель |
| `api_keys` | Префикс, bcrypt-хеш ключа, владелец, активность и срок действия. Полный ключ выдаётся при создании |
| `regions`, `federal_districts` | Справочники регионов и округов, коды обоих источников в записи региона |

Текущая вершина Alembic — `b87d2c49a0e3` (индексы поиска по вакансиям и расширение `pg_trgm`). Для фоновой очистки есть файл-заготовка [clean_vacancies.py](app/background_tasks/clean_vacancies.py). В приложении зарегистрирован обработчик SlowAPI, правил ограничения частоты на маршрутах сейчас нет.

## Конфигурация и запуск

Имена и значения по умолчанию проверяй по [шаблону .env](.env.example), [app/core/settings.py](app/core/settings.py) и [docker-compose.yml](docker-compose.yml).

| Область | Переменные и особенности |
| --- | --- |
| База | `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_NAME` читает FastAPI. `POSTGRES_DB` читает контейнер PostgreSQL при инициализации. Задай оба имени базы одинаковыми. Для Compose используй `db` и порт `5432`, с Windows к опубликованному порту — `localhost` и `5435`. Прежний формат `POSTGRES_HOST=localhost:5435` поддерживается без явного `POSTGRES_PORT`. |
| HH и ключи | `ACCESS_TOKEN_HH`, `MASTER_API_KEY` |
| Админка | `ADMIN_LOGIN`, `ADMIN_PASSWORD`, `SECRET_KEY` |
| LLM | `LLM_API_KEY`, `LLM_API_URL`, `LLM_MODEL` требуются при загрузке настроек приложения, в том числе для импорта и запуска Alembic. `LLM_TIMEOUT`, `LLM_RETRIES`, `LLM_RETRY_DELAY`, `LLM_MAX_RETRY_DELAY` и `LLM_JSON_MODE` настраиваются отдельно. |
| Логирование | Опциональный `LOGGING_CONFIG_PATH`, по умолчанию корневой `logging.ini`. |

Compose запускает `db`, `api_service` и `nginx`. Порты хоста — 5435, 8000 и 90 соответственно. `api_service` ждёт готовности PostgreSQL по `pg_isready`. [entrypoint.sh](entrypoint.sh) выставляет пути импорта, применяет `alembic upgrade head` и запускает Hypercorn с одним воркером. В Nginx для ассистента установлен таймаут 290 секунд, для остальных путей — 90 секунд. При изменении `LLM_TIMEOUT` или `LLM_RETRIES` сверяй полный бюджет попыток и ожидания с [конфигурацией Nginx](nginx/default.conf). В [GitHub Actions](.github/workflows/deploy.yml) push в `main` запускает checkout. Серверный шаг закомментирован.

Клиент hh.ru сначала использует обычный DNS. При ошибке соединения он повторяет запрос через `HH_FALLBACK_IP` с исходным именем `api.hh.ru` для HTTP и проверки TLS. Ответы с HTTP-статусом обрабатываются штатно. Compose передаёт `185.129.102.30` по умолчанию, пустое значение отключает резервный маршрут. `HH_CONNECT_TIMEOUT` ограничивает ожидание соединения, когда настроен резервный IP. Адрес использовали как временный обход с мая 2026 года, в декабре на проде повторился таймаут по DNS. При диагностике сравни два маршрута с того хоста, на котором происходит сбой.

Команды из корня на Windows, с активированным окружением Python 3.12 и заполненной локальной конфигурацией:

~~~powershell
python -m pip install -r requirements.txt
$env:PYTHONPATH = (Resolve-Path .\app).Path
python -m alembic heads
python -m alembic upgrade head
hypercorn app.main:app --reload
~~~

Для Compose используй `docker compose up --build`. Swagger через прокси доступен по `http://localhost:90/docs`, админка — по `http://localhost:90/admin`.

## Проверки и исходное состояние

- `python -m pytest -q` проверяет обезличивание, повторы LLM, применение таймаута, формат JSON для анкет, совместимость настроек БД и изоляцию cookies HTTPX.
- Задай `WFO_SEARCH_TEST_DSN` для изолированной PostgreSQL с применёнными миграциями, чтобы `pytest` проверил текстовый поиск, ранжирование, пагинацию и общие фильтры на реальной БД.
- Перед изменением маршрутов сравнивай OpenAPI с исходным контрактом. Сохраняй `operationId`, поскольку они используются генераторами SDK.
- Для проверки PostgreSQL используй изолированную БД. `python -m alembic heads` показывает актуальную вершину, `alembic upgrade head` применяет миграции. Конфигурацию Compose можно проверить через `docker compose --env-file .env.example config --quiet --no-env-resolution`.
- `python -m ruff check .` проверяет сортировку импортов по [pyproject.toml](pyproject.toml).

## План публичного интерфейса

В репозитории сейчас есть веб-интерфейс SQLAdmin. В предыдущей документации запланирован отдельный клиент в `frontend/` на Next.js 15 App Router и TypeScript. Основные страницы — форма «округ → регион → город» (`/`), выдача с фильтрами (`/vacancies`), детали (`/vacancies/[id]`) и избранное (`/favorites`). Предложенный стек включает Tailwind CSS 4, React Aria, TanStack Query v5, React Hook Form и Zustand.

План предусматривает серверный прокси `src/app/api/v1/[...path]/route.ts` для добавления `X-Api-Key` и хранение внешнего `user_id` у клиента. Для размещения планировался отдельный сервис `frontend` с сохранением проксирования FastAPI для API и документации.

Для публичного интерфейса сохранён приоритет доступности: семантическая разметка, видимый фокус, управление с клавиатуры, подписи полей, объявление асинхронных изменений через live-регионы, перевод фокуса после навигации и проверка масштабирования. В плане фигурируют React Aria, axe-core и ручная проверка с NVDA и Firefox. Визуальные правила и подробности доступности описаны в [DESIGN_GUIDE.md](DESIGN_GUIDE.md).

[README.md](README.md) содержит обзор запуска и API. Для архитектурных и клиентских примеров используй [FASTAPI_PATTERNS.md](FASTAPI_PATTERNS.md) и [LLM_CLIENT_REFERENCE.md](LLM_CLIENT_REFERENCE.md). При расхождениях сверяй поведение по исходному коду, схемам и миграциям.
