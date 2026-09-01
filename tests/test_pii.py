import pytest

from privacy.pii import (
    PiiRedactionContext,
    neutralize_pii_placeholders,
    pii_redaction_scope,
    redact_pii_text,
    redact_pii_value,
)


def test_redacts_supported_personal_data_types():
    text = (
        'Меня зовут Иванов Иван Иванович, email ivan.petrov@example.com, '
        'телефон +7 (927) 123-45-67, СНИЛС 123-456-789 00, '
        'паспорт 63 12 123456.'
    )

    with pii_redaction_scope():
        redacted = redact_pii_text(text)

    for personal_value in (
        'Иванов Иван Иванович',
        'ivan.petrov@example.com',
        '+7 (927) 123-45-67',
        '123-456-789 00',
        '63 12 123456',
    ):
        assert personal_value not in redacted
    assert '[ФИО_1]' in redacted
    assert '[EMAIL_1]' in redacted
    assert '[ТЕЛЕФОН_1]' in redacted
    assert '[СНИЛС_1]' in redacted
    assert '[ПАСПОРТ_1]' in redacted


@pytest.mark.parametrize(
    ('text', 'expected'),
    [
        ('меня зовут алексей', 'меня зовут [ФИО_1]'),
        ('я, кстати, Кирилл инвалид по зрению', 'я, кстати, [ФИО_1] инвалид по зрению'),
        ('ФИО: иванов и. и.', 'ФИО: [ФИО_1]'),
        ('меня зовут john smith', 'меня зовут [ФИО_1]'),
    ],
)
def test_redacts_names_after_self_identification(text: str, expected: str):
    with pii_redaction_scope():
        assert redact_pii_text(text) == expected


@pytest.mark.parametrize(
    'text',
    [
        'я хочу получить консультацию',
        'меня зовут на работу',
        'закон Яровой',
        'Явка обязательна',
        'ясли для ребёнка',
        'Вера, помоги разобраться',
        'номер дела 9991234567',
        '4276 3800 1234 5678',
    ],
)
def test_does_not_damage_common_text_and_ambiguous_numbers(text: str):
    with pii_redaction_scope():
        assert redact_pii_text(text) == text


def test_redacts_contextual_phone_without_country_code():
    with pii_redaction_scope():
        assert redact_pii_text('позвоните мне по номеру 999 123 45 67') == (
            'позвоните мне по номеру [ТЕЛЕФОН_1]'
        )


def test_aliases_are_stable_inside_one_scope():
    with pii_redaction_scope():
        first = redact_pii_text('Почта User.Name@example.com')
        second = redact_pii_text('Ещё раз user.name@example.com')

    assert first.endswith('[EMAIL_1]')
    assert second.endswith('[EMAIL_1]')


def test_existing_placeholders_are_not_reused_for_new_values():
    context = PiiRedactionContext()
    context.reserve_aliases('Существуют [EMAIL_1], [EMAIL_3] и [ФИО_2].')

    assert redact_pii_text('new@example.com', context) == '[EMAIL_4]'
    assert redact_pii_text('Меня зовут Анна', context) == 'Меня зовут [ФИО_3]'


def test_recursive_redaction_uses_one_context_for_nested_values():
    with pii_redaction_scope():
        redacted = redact_pii_value(
            {
                'answer': 'Меня зовут Алексей, email user@example.com',
                'items': ['Повторный email USER@example.com', 42, None],
            }
        )

    assert redacted == {
        'answer': 'Меня зовут [ФИО_1], email [EMAIL_1]',
        'items': ['Повторный email [EMAIL_1]', 42, None],
    }


def test_neutralizes_placeholders_without_restoring_personal_values():
    neutralized, counts = neutralize_pii_placeholders(
        '[ФИО_1], свяжитесь через [EMAIL_1] или [ТЕЛЕФОН_1].'
    )

    assert neutralized == (
        'соискатель, свяжитесь через указанный адрес электронной почты '
        'или указанный номер телефона.'
    )
    assert counts == {'ФИО': 1, 'EMAIL': 1, 'ТЕЛЕФОН': 1}
