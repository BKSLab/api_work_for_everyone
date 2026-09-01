import asyncio
import json
import os

for key, value in {
    'ACCESS_TOKEN_HH': 'test',
    'MASTER_API_KEY': 'test',
    'SECRET_KEY': 'test',
    'ADMIN_LOGIN': 'test',
    'ADMIN_PASSWORD': 'test',
    'POSTGRES_HOST': 'localhost',
    'POSTGRES_USER': 'test',
    'POSTGRES_PASSWORD': 'test',
    'POSTGRES_NAME': 'test',
    'LLM_API_KEY': 'test',
    'LLM_API_URL': 'https://llm.example.test/v1/chat/completions',
    'LLM_MODEL': 'test-model',
}.items():
    os.environ.setdefault(key, value)

class _FakeResponse:
    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {
            'choices': [
                {'message': {'content': '<p>[ФИО_1], результат готов.</p>'}}
            ]
        }


class _CapturingHttpClient:
    def __init__(self) -> None:
        self.payload: dict | None = None

    async def post(self, *, url: str, headers: dict, data: str) -> _FakeResponse:
        self.payload = json.loads(data)
        return _FakeResponse()


def test_llm_http_boundary_redacts_payload_and_neutralizes_output():
    from clients.llm import LlmClient

    http_client = _CapturingHttpClient()
    client = LlmClient(
        httpx_client=http_client,
        model='test-model',
        url='https://llm.example.test/v1/chat/completions',
        headers={'Authorization': 'Bearer test'},
    )
    personal_values = (
        'Иванов Иван Иванович',
        'ivan@example.com',
        '+7 (927) 123-45-67',
        '123-456-789 00',
        '63 12 123456',
    )
    content = (
        'Меня зовут Иванов Иван Иванович, ivan@example.com, '
        '+7 (927) 123-45-67, СНИЛС 123-456-789 00, '
        'паспорт 63 12 123456.'
    )

    result = asyncio.run(
        client.get_llm_response(content=content, prompt='Помоги соискателю.')
    )

    assert http_client.payload is not None
    sent_content = http_client.payload['messages'][1]['content']
    for personal_value in personal_values:
        assert personal_value not in sent_content
    for placeholder in (
        '[ФИО_1]',
        '[EMAIL_1]',
        '[ТЕЛЕФОН_1]',
        '[СНИЛС_1]',
        '[ПАСПОРТ_1]',
    ):
        assert placeholder in sent_content
    assert result == '<p>соискатель, результат готов.</p>'
