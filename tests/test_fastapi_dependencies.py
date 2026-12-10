from contextlib import aclosing
from types import SimpleNamespace

import httpx
import pytest

from core.settings import DBSettings
from dependencies.http_client import get_http_session


def test_postgres_url_preserves_legacy_port_and_options():
    settings = DBSettings(
        _env_file=None,
        postgres_host='localhost:5435',
        postgres_port=None,
        postgres_user='fixture',
        postgres_password='dummy%40password',
        postgres_name='jobs?ssl=require',
    )

    url = settings.url_connect
    assert url.host == 'localhost' and url.port == 5435
    assert url.database == 'jobs' and url.normalized_query == {'ssl': ('require',)}
    assert url.password == 'dummy@password'
    assert settings.model_copy(update={'postgres_port': 5436}).url_connect.port == 5436


@pytest.mark.asyncio
async def test_http_client_cookies_are_isolated_between_requests(monkeypatch):
    seen_cookies = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen_cookies.append(request.headers.get('Cookie'))
        return httpx.Response(200, headers={'Set-Cookie': 'session=fixture; Path=/'})

    client_class = httpx.AsyncClient

    def test_client(**kwargs):
        return client_class(**kwargs, transport=httpx.MockTransport(respond))

    monkeypatch.setattr('dependencies.http_client.httpx.AsyncClient', test_client)
    settings = SimpleNamespace(app=SimpleNamespace(
        http_timeout=10, http_max_connections=10, http_max_keepalive_connections=5,
    ))

    for _ in range(2):
        async with aclosing(get_http_session(settings)) as dependency:
            client = await anext(dependency)
            await client.get('https://provider.example.test')
            await client.get('https://provider.example.test')
        assert client.is_closed

    assert seen_cookies == [None, 'session=fixture', None, 'session=fixture']
