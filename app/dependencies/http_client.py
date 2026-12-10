import asyncio
from collections.abc import AsyncIterator
from typing import Annotated

import httpx
from fastapi import Depends

from dependencies.settings import SettingsDep


async def get_http_session(settings: SettingsDep) -> AsyncIterator[httpx.AsyncClient]:
    """Создаёт HTTP-клиент с отдельным хранилищем cookies на запрос."""
    http = settings.app
    limits = httpx.Limits(
        max_connections=http.http_max_connections,
        max_keepalive_connections=http.http_max_keepalive_connections,
    )
    # При создании HTTPX загружает сертификаты с диска.
    client = await asyncio.to_thread(httpx.AsyncClient, timeout=http.http_timeout, limits=limits)
    async with client:
        yield client


HTTPClientDep = Annotated[
    httpx.AsyncClient, Depends(get_http_session)
]
