from ipaddress import IPv4Address

import httpx
import pytest

from clients.hh_api_client import HHClient
from core.settings import AppSettings


@pytest.fixture
def hh_settings() -> AppSettings:
    return AppSettings(
        _env_file=None,
        access_token_hh='fixture-hh-token',
        master_api_key='fixture-master-key',
        secret_key='fixture-secret-key',
        admin_login='fixture-admin',
        admin_password='fixture-password',
        hh_connect_timeout=4,
        hh_fallback_ip=IPv4Address('192.0.2.10'),
    )


@pytest.mark.asyncio
async def test_hh_falls_back_on_connect_timeout(hh_settings: AppSettings):
    attempts = []

    def respond(request: httpx.Request) -> httpx.Response:
        attempts.append(request)
        if request.url.host == 'api.hh.ru':
            raise httpx.ConnectTimeout('Primary connection timed out', request=request)
        return httpx.Response(200, json={'items': [{'id': '123'}], 'pages': 1})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http_client:
        client = HHClient(http_client, hh_settings)
        result = await client.get_vacancies_in_location('Уфа', '1347')

    assert result == [{'id': '123'}]
    primary, fallback = attempts
    assert fallback.url == primary.url.copy_with(host='192.0.2.10')
    assert fallback.headers['Host'] == 'api.hh.ru'
    assert fallback.headers['Authorization'] == primary.headers['Authorization']
    assert fallback.extensions['sni_hostname'] == 'api.hh.ru'
    assert primary.extensions['timeout']['connect'] == 4


@pytest.mark.asyncio
async def test_hh_does_not_fall_back_on_http_response(hh_settings: AppSettings):
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == 'api.hh.ru'
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http_client:
        client = HHClient(http_client, hh_settings)
        result = await client.get_one_vacancy('123')

    assert result['search_status'] == 'not_found'
