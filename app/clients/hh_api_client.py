import asyncio
import logging
from pprint import pformat

import httpx
from fastapi import status

from core.settings import AppSettings
from exceptions.api_clients import HHAPIRequestError

logger = logging.getLogger(__name__)


class HHClient:
    """Клас для взаимодействия API hh.ru для загрузки вакансий."""

    SOCIAL_PROTECTED_HH: str = 'accept_handicapped'
    VACANCIES_PER_ONE_PAGE_HH: int = 100
    FIRST_PAGE: int = 0
    FIRST_ELEMENT: int = 1
    VACANCY_URL: str = "https://api.hh.ru/vacancies/"

    def __init__(self, httpx_client: httpx.AsyncClient, settings: AppSettings) -> None:
        self.httpx_client = httpx_client
        self.headers = {
            "Authorization": f"Bearer {settings.access_token_hh.get_secret_value()}"
        }
        # HH ограничивает число параллельных соединений по IP.
        self._semaphore = asyncio.Semaphore(settings.hh_max_concurrent_requests)
        self.max_retries = settings.hh_max_retries
        self.retry_delay = settings.hh_retry_delay
        self.fallback_ip = settings.hh_fallback_ip
        timeouts = httpx_client.timeout.as_dict()
        if self.fallback_ip is not None:
            timeouts["connect"] = settings.hh_connect_timeout
        self.timeout = httpx.Timeout(**timeouts)

    async def _get(self, url: str, params: dict | None) -> httpx.Response:
        """Использует резервный адрес при сетевой ошибке запроса к hh.ru."""
        address = httpx.URL(url)
        try:
            return await self.httpx_client.get(
                address, headers=self.headers, params=params, timeout=self.timeout,
            )
        except (httpx.NetworkError, httpx.ConnectTimeout, httpx.RemoteProtocolError) as error:
            if self.fallback_ip is None or address.host != "api.hh.ru" or address.scheme != "https":
                raise
            logger.warning("⚠️ Ошибка соединения с hh.ru (%s). Используется резервный IP.", type(error).__name__)
            return await self.httpx_client.get(
                address.copy_with(host=str(self.fallback_ip)),
                headers={**self.headers, "Host": address.host},
                params=params,
                timeout=self.timeout,
                extensions={"sni_hostname": address.host},
            )

    async def _request_to_api_hh(self, url: str, params: dict | None = None) -> dict:
        """Запрос к API портала 'hh.ru'."""
        logger.info("🌐 Запрос к API hh.ru. URL: %s, параметры: %s", url, pformat(params))
        try:
            response = await self._get(url, params)
            response.raise_for_status()
            response_data = response.json()
            if not isinstance(response_data, dict):
                raise ValueError("Ожидался JSON-объект")
            return {"status": True, "search_status": "success", "response_data": response_data}

        except httpx.HTTPStatusError as error:
            status_code = error.response.status_code
            if status_code == status.HTTP_404_NOT_FOUND:
                logger.warning(
                    "⚠️ Запрос к API hh.ru не дал результатов (404). URL: %s, параметры: %s",
                    error.request.url, pformat(params),
                )
                return {"status": True, "search_status": "not_found", "response_data": {}}

            logger.error(
                "❌ Ошибка HTTP при запросе к API hh.ru. Статус: %s, URL: %s",
                status_code, url,
            )
            return {"status": False, "search_status": "request_error", "response_data": {}}

        except httpx.RequestError as error:
            logger.error(
                "❌ Ошибка сети при запросе к API hh.ru. URL: %s, тип: %s, детали: %s",
                error.request.url, type(error).__name__, repr(error),
                exc_info=True,
            )
            return {"status": False, "search_status": "request_error", "response_data": {}}

        except ValueError:
            logger.error(
                "❌ Некорректный JSON при запросе к API hh.ru. URL: %s", url,
            )
            return {"status": False, "search_status": "request_error", "response_data": {}}

    # --- SEQUENTIAL BACKUP — раскомментировать для отката, если concurrent-версия сломается ---
    # async def _get_many_vacancies_in_location_sequential(
    #     self,
    #     region_code_hh: str,
    #     location: str,
    #     count_pages: int,
    #     first_page_vacancies: list,
    # ):
    #     """Загружает вакансии последовательно страница за страницей (резервная реализация)."""
    #     logger.info(
    #         '⚡ [SEQUENTIAL] Загрузка нескольких страниц вакансий (hh.ru). '
    #         'Регион: %s, населённый пункт: %s, страниц: %s',
    #         region_code_hh, location, count_pages,
    #     )
    #     all_vacancies = first_page_vacancies.copy()
    #     for page in range(1, count_pages):
    #         logger.info('📋 Загрузка страницы %s из %s (hh.ru).', page + 1, count_pages)
    #         params = {
    #             "page": page,
    #             "per_page": self.VACANCIES_PER_ONE_PAGE_HH,
    #             "area": region_code_hh,
    #             "text": location,
    #             "label": self.SOCIAL_PROTECTED_HH,
    #         }
    #         vacancies_request_result = await self._request_to_api_hh(
    #             url=self.VACANCY_URL, params=params
    #         )
    #         status = vacancies_request_result.get("status")
    #         if not status:
    #             raise HHAPIRequestError(
    #                 error_details="Ошибка при загрузке вакансий (многостраничный запрос).",
    #                 request_url=self.VACANCY_URL,
    #                 request_params=params
    #             )
    #         response_data: dict = vacancies_request_result.get("response_data", {})
    #         vacancies_for_page: list = response_data.get('items', [])
    #         all_vacancies.extend(vacancies_for_page)
    #     logger.info('✅ [SEQUENTIAL] Загрузка завершена (hh.ru). Всего вакансий: %s.', len(all_vacancies))
    #     return all_vacancies
    # --- END SEQUENTIAL BACKUP ---

    def _build_page_params(self, region_code_hh: str, location: str, page: int) -> dict:
        """Формирует параметры запроса для одной страницы вакансий."""
        return {
            "page": page,
            "per_page": self.VACANCIES_PER_ONE_PAGE_HH,
            "area": region_code_hh,
            "text": location,
            "label": self.SOCIAL_PROTECTED_HH,
        }

    async def _request_with_retry(self, url: str, params: dict | None = None) -> dict:
        """Выполняет запрос к API hh.ru с повторами при ошибке."""
        for attempt in range(1, self.max_retries + 1):
            result = await self._request_to_api_hh(url=url, params=params)
            if result.get("status"):
                return result
            if attempt < self.max_retries:
                logger.warning(
                    "⚠️ Попытка %d/%d не удалась (hh.ru). Повтор через %.1fс. URL: %s",
                    attempt, self.max_retries, self.retry_delay, url,
                )
                await asyncio.sleep(self.retry_delay)
        return result

    async def _request_page_with_semaphore(self, region_code_hh: str, location: str, page: int) -> dict:
        """Запрашивает одну страницу вакансий с учётом семафора rate limit."""
        async with self._semaphore:
            params = self._build_page_params(region_code_hh, location, page)
            return await self._request_with_retry(url=self.VACANCY_URL, params=params)

    async def _get_many_vacancies_in_location(
        self,
        region_code_hh: str,
        location: str,
        count_pages: int,
        first_page_vacancies: list,
    ) -> list:
        """Загружает вакансии параллельно по всем страницам (concurrent-реализация).

        Страницы 1..count_pages-1 запрашиваются одновременно через asyncio.gather
        с ограничением MAX_CONCURRENT_REQUESTS для соблюдения rate limit HH.ru API.
        Страница 0 уже загружена вызывающим кодом и передаётся в first_page_vacancies.
        """
        logger.info(
            '⚡ [CONCURRENT] Загрузка нескольких страниц вакансий (hh.ru). '
            'Регион: %s, населённый пункт: %s, страниц: %s',
            region_code_hh, location, count_pages,
        )

        tasks = [
            self._request_page_with_semaphore(region_code_hh, location, page)
            for page in range(1, count_pages)
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        all_vacancies = first_page_vacancies.copy()
        for page_num, result in enumerate(results, start=1):
            if isinstance(result, Exception):
                raise HHAPIRequestError(
                    error_details=f"Ошибка при параллельной загрузке страницы {page_num} (hh.ru): {result}",
                    request_url=self.VACANCY_URL,
                    request_params=self._build_page_params(region_code_hh, location, page_num),
                )
            if not result.get("status"):
                raise HHAPIRequestError(
                    error_details=f"Ошибка ответа API при загрузке страницы {page_num} (hh.ru).",
                    request_url=self.VACANCY_URL,
                    request_params=self._build_page_params(region_code_hh, location, page_num),
                )
            vacancies_for_page: list = result.get("response_data", {}).get("items", [])
            all_vacancies.extend(vacancies_for_page)

        logger.info('✅ [CONCURRENT] Загрузка завершена (hh.ru). Всего вакансий: %s.', len(all_vacancies))
        return all_vacancies

    async def get_vacancies_in_location(
        self, location: str, region_code_hh: str,
    ) -> list[dict]:
        """Получение данных вакансий в регионе."""
        logger.info("🔍 Поиск вакансий на hh.ru. Регион: %s, населённый пункт: %s", region_code_hh, location)
        params = {
            "page": self.FIRST_PAGE,
            "per_page": self.VACANCIES_PER_ONE_PAGE_HH,
            "area": region_code_hh,
            "text": location,
            "label": self.SOCIAL_PROTECTED_HH,
        }
        vacancies_request_result = await self._request_with_retry(
            url=self.VACANCY_URL, params=params
        )
        status = vacancies_request_result.get("status")
        if not status:
            raise HHAPIRequestError(
                error_details="Ошибка при выполнении первого запроса вакансий.",
                request_url=self.VACANCY_URL,
                request_params=params
            )

        response_data: dict = vacancies_request_result.get("response_data", {})
        count_pages = response_data.get("pages", 0)
        logger.info("📋 Найдено страниц с вакансиями (hh.ru): %s.", count_pages)

        found_vacancies = response_data.get("items", [])
        if count_pages > self.FIRST_ELEMENT:
            found_vacancies = await self._get_many_vacancies_in_location(
                region_code_hh=region_code_hh,
                location=location,
                count_pages=count_pages,
                first_page_vacancies=found_vacancies,
            )

        logger.info(
            "✅ Поиск вакансий на hh.ru завершён. Найдено: %s. Регион: %s, населённый пункт: %s.",
            len(found_vacancies), region_code_hh, location,
        )
        return found_vacancies

    async def get_one_vacancy(self, vacancy_id: str) -> dict:
        """Получение подробную информацию по одной вакаснии."""
        logger.info("🔍 Запрос детальной информации по вакансии hh.ru. ID: %s", vacancy_id)
        request_url = "".join([self.VACANCY_URL, vacancy_id])
        vacancy_request_result = await self._request_to_api_hh(
            url=request_url
        )
        status = vacancy_request_result.get("status")
        search_status = vacancy_request_result.get("search_status")
        if not status:
            raise HHAPIRequestError(
                error_details="Ошибка при запросе детальной информации по вакансии.",
                request_url=request_url
            )

        if search_status == "success":
            logger.info("✅ Вакансия hh.ru найдена. ID: %s", vacancy_id)
        elif search_status == "not_found":
            logger.warning("⚠️ Вакансия hh.ru не найдена. ID: %s", vacancy_id)

        return vacancy_request_result
