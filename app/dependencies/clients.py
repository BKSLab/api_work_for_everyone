from typing import Annotated

from fastapi import Depends

from clients.hh_api_client import HHClient
from clients.llm import LlmClient
from clients.tv_api_client import TVClient
from dependencies.http_client import HTTPClientDep
from dependencies.settings import SettingsDep


def get_hh_client(httpx_client: HTTPClientDep, settings: SettingsDep) -> HHClient:
    return HHClient(httpx_client=httpx_client, settings=settings.app)


def get_tv_client(httpx_client: HTTPClientDep, settings: SettingsDep) -> TVClient:
    return TVClient(httpx_client=httpx_client, settings=settings.app)


def get_llm_client(httpx_client: HTTPClientDep, settings: SettingsDep) -> LlmClient:
    llm = settings.llm
    return LlmClient(
        httpx_client=httpx_client,
        model=llm.llm_model,
        url=llm.llm_api_url.get_secret_value(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {llm.llm_api_key.get_secret_value()}",
        },
        timeout=llm.llm_timeout,
        retries=llm.llm_retries,
        delay=llm.llm_retry_delay,
        max_delay=llm.llm_max_retry_delay,
        json_mode=llm.llm_json_mode,
        extra_payload={"reasoning_effort": "low", "include_reasoning": False},
    )


HHClientDep = Annotated[
    HHClient, Depends(get_hh_client)
]


TVClientDep = Annotated[
    TVClient, Depends(get_tv_client)
]


LlmClientDep = Annotated[
    LlmClient, Depends(get_llm_client)
]
