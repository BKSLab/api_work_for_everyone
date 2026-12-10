import json

import httpx
import pytest
from pydantic import BaseModel

from clients.llm import LlmClient
from exceptions.llm import LlmApiRequestError

TEST_LLM_URL = 'https://llm.example.test/v1/chat/completions'


class Questionnaire(BaseModel):
    questions: list[str]


@pytest.mark.asyncio
async def test_llm_http_boundary_redacts_payload_and_neutralizes_output():
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={
            'choices': [{'message': {'content': '<p>[ФИО_1], результат готов.</p>'}}],
        })

    personal_values = (
        'Иванов Иван Иванович',
        'ivan@example.com',
        '+7 (927) 123-45-67',
        '63 12 123456',
        '112-233-445 95',
    )
    content = (
        'Меня зовут Иванов Иван Иванович. Пишите на ivan@example.com. '
        'Телефон +7 (927) 123-45-67. Паспорт 63 12 123456.'
    )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http_client:
        client = LlmClient(
            http_client, 'test-model', TEST_LLM_URL, {'Content-Type': 'application/json'},
            extra_payload={'metadata': {'note': 'СНИЛС 112-233-445 95'}},
        )
        result = await client.get_llm_response(content=content, prompt='Помоги соискателю.')

    assert len(requests) == 1
    payload = requests[0]
    assert 'response_format' not in payload
    sent_payload = json.dumps(payload, ensure_ascii=False)
    assert all(value not in sent_payload for value in personal_values)
    for placeholder in ('[ФИО_1]', '[EMAIL_1]', '[ТЕЛЕФОН_1]', '[ПАСПОРТ_1]'):
        assert placeholder in payload['messages'][1]['content']
    assert '[СНИЛС_1]' in payload['metadata']['note']
    assert result == '<p>соискатель, результат готов.</p>'


@pytest.mark.asyncio
@pytest.mark.parametrize('json_mode', [True, False])
async def test_llm_retries_invalid_structure_and_schema(json_mode: bool):
    payloads = []
    responses = iter([
        {'choices': [{'message': None}]},
        {'choices': [{'message': {'content': '{"questions": 1}'}}]},
        {'choices': [{'message': {'content': '{"questions": ["Какой у вас опыт?"]}'}}]},
    ])

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.extensions['timeout']['read'] == 7
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json=next(responses))

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http_client:
        client = LlmClient(
            http_client, 'test-model', TEST_LLM_URL, {},
            timeout=7, delay=0, json_mode=json_mode, extra_payload={'reasoning_effort': 'low'},
        )
        result = await client.get_llm_response(
            content='Данные вакансии', prompt='Верни JSON.', schema=Questionnaire,
        )

    assert result == Questionnaire(questions=['Какой у вас опыт?'])
    assert len(payloads) == 3
    for payload in payloads:
        assert payload.get('response_format') == ({'type': 'json_object'} if json_mode else None)
        assert payload['reasoning_effort'] == 'low'
        assert 'temperature' not in payload


@pytest.mark.asyncio
async def test_llm_exhausts_retries_without_logging_provider_content(caplog):
    responses = iter([
        httpx.Response(503, text='private-provider-diagnostics'),
        httpx.Response(200, text='private-invalid-response'),
    ])

    def respond(_request: httpx.Request) -> httpx.Response:
        return next(responses)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http_client:
        client = LlmClient(http_client, 'test-model', TEST_LLM_URL, {}, retries=2, delay=0)
        with pytest.raises(LlmApiRequestError) as error:
            await client.get_llm_response(content='Данные вакансии', prompt='Помоги соискателю.')

    assert error.value.status_code == 500
    assert 'невалидный JSON' in error.value.detail
    assert 'HTTP 503' in caplog.text
    assert 'private-provider-diagnostics' not in caplog.text
    assert 'private-invalid-response' not in caplog.text
