"""Локальное обезличивание текста перед передачей во внешнюю LLM.

Распознанные значения заменяются стабильными маркерами только на время одного
LLM-запроса. Исходные данные остаются внутри приложения и не восстанавливаются
в ответе модели.
"""

import logging
import re
import warnings
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from natasha import Doc, NewsEmbedding, NewsNERTagger, Segmenter
from yargy import Parser, and_, or_, rule
from yargy.predicates import eq, gram, length_eq
from yargy.predicates import type as token_type

logger = logging.getLogger('api_work_for_everyone')

EMAIL_KIND = 'EMAIL'
PERSON_KIND = 'PERSON'
PHONE_KIND = 'PHONE'
SNILS_KIND = 'SNILS'
PASSPORT_KIND = 'PASSPORT'


@dataclass(frozen=True)
class _PiiPlaceholderSpec:
    """Описание маркера и безопасного текста для ответа модели."""

    label: str
    neutral_text: str


_PII_PLACEHOLDER_SPECS = {
    EMAIL_KIND: _PiiPlaceholderSpec(
        label='EMAIL',
        neutral_text='указанный адрес электронной почты',
    ),
    PERSON_KIND: _PiiPlaceholderSpec(
        label='ФИО',
        neutral_text='соискатель',
    ),
    PHONE_KIND: _PiiPlaceholderSpec(
        label='ТЕЛЕФОН',
        neutral_text='указанный номер телефона',
    ),
    SNILS_KIND: _PiiPlaceholderSpec(
        label='СНИЛС',
        neutral_text='указанные данные СНИЛС',
    ),
    PASSPORT_KIND: _PiiPlaceholderSpec(
        label='ПАСПОРТ',
        neutral_text='указанные паспортные данные',
    ),
}
_PLACEHOLDER_LABELS = {
    kind: spec.label for kind, spec in _PII_PLACEHOLDER_SPECS.items()
}
_PLACEHOLDER_KINDS_BY_LABEL = {
    label: kind for kind, label in _PLACEHOLDER_LABELS.items()
}
_PLACEHOLDER_PATTERN = re.compile(
    rf'\[(?P<label>{"|".join(map(re.escape, _PLACEHOLDER_KINDS_BY_LABEL))})_'
    r'(?P<index>[1-9]\d*)\]'
)

_EMAIL_PATTERN = re.compile(
    r"(?<![\w@])[\w.!#$%&'*+/=?^`{|}~-]+@(?:[\w-]+\.)+[\w-]{2,63}(?![\w@])",
    re.UNICODE,
)
_PHONE_PATTERN = re.compile(
    r'(?<!\d)(?:\+?7|8)(?:[\s().-]*\d){10}(?![\s()-]*\d)'
)
_CONTEXTUAL_PHONE_PATTERN = re.compile(
    r'(?ix)(?:'
    r'\b(?:телефон(?:а|у|ом|е)?|номер\s+телефона|'
    r'мобильный\s+номер|контактный\s+номер)\b'
    r'|(?<!\w)тел\.\s*'
    r'|\b(?:позвоните|звоните|позвонить|звонить)\b'
    r'(?:\s+(?:мне\s+)?по\s+номеру)?'
    r'|\b(?:whatsapp|whats\s*app|ватсап|вотсап)\b'
    r')\s*(?::|№|[-—])?\s*'
    r'(?P<value>(?<!\d)\(?\d(?:[\s().-]*\d){9})(?![\s()-]*\d)'
)
_SNILS_PATTERN = re.compile(r'(?<!\d)\d{3}-\d{3}-\d{3}[ -]\d{2}(?!\d)')
_PASSPORT_PATTERN = re.compile(
    r'(?i)(?:паспорт(?:а)?|серия(?:\s+и\s+номер)?)\s*[:№]?\s*'
    r'(?P<value>\d{2}\s?\d{2}\s?\d{6})(?!\d)'
)
_RUSSIAN_FULL_NAME_PATTERN = re.compile(
    r'(?i)(?<![а-яё-])(?P<value>'
    r'[а-яё-]{2,}\s+[а-яё-]{2,}\s+'
    r'[а-яё-]*(?:ович|евич|ильич|овна|евна|ична)'
    r')(?![а-яё-])'
)
_EXPLICIT_PERSON_MARKER_PATTERN = re.compile(
    r'(?ix)(?:'
    r'\b(?:меня\s+зовут|мо[её]\s+имя|мо(?:е|ё|и)\s+фио)\b'
    r'|(?<!\w)ф\s*\.\s*и\s*\.\s*о\s*\.?'
    r'|\bфио\b(?=\s*[:—-])'
    r'|\bфамилия\s*,?\s*имя\s*,?\s*отчество\b(?=\s*[:—-])'
    r')\s*(?::|[-—])?\s*'
)
_SELF_IDENTIFICATION_ASIDE_PATTERN = (
    r'(?:кстати|вообще(?:-то)?|между\s+прочим|если\s+что|на\s+самом\s+деле)'
)
_I_AM_PERSON_MARKER_PATTERN = re.compile(
    rf'(?ix)\bя\b'
    rf'(?:\s*,?\s*{_SELF_IDENTIFICATION_ASIDE_PATTERN}\s*,?)?'
    r'\s*(?::|[-—])?\s*'
)
_NAME_OPENING_DELIMITER_PATTERN = re.compile(r'''[\s«„“"'(]*''')
_FALLBACK_PERSON_COMPONENT_PATTERN = re.compile(
    r'(?:[А-ЯЁа-яёA-Za-z]{2,}'
    r'(?:[-‑\'’][А-ЯЁа-яёA-Za-z]{2,})*|[А-ЯЁа-яёA-Za-z]\.)'
    r'(?![\w\'’‑-])'
)
_SAFE_PERSON_ENTITIES = frozenset({'вера'})
_SELF_IDENTIFICATION_PREFIX = re.compile(
    rf'(?ix)(?:'
    rf'\bя\b(?:\s*,?\s*{_SELF_IDENTIFICATION_ASIDE_PATTERN}\s*,?)?'
    r'|\bменя\s+зовут'
    r'|\bмо[её]\s+имя'
    r')\s*(?:[-—:]\s*)?$'
)

# Yargy распознаёт имена, фамилии и отчества в нижнем регистре. Неизвестные и
# латинские токены разрешены только после явного маркера самоидентификации.
_KNOWN_PERSON_TOKEN = rule(
    and_(token_type('RU'), or_(gram('Name'), gram('Surn'), gram('Patr')))
)
_UNKNOWN_PERSON_TOKEN = rule(
    or_(and_(token_type('RU'), gram('UNKN')), token_type('LATIN'))
)
_PERSON_TOKEN = or_(_KNOWN_PERSON_TOKEN, _UNKNOWN_PERSON_TOKEN)
_PERSON_INITIAL = rule(and_(token_type('RU'), length_eq(1)), eq('.'))
_HYPHENATED_PERSON_TOKEN = rule(_PERSON_TOKEN, eq('-'), _PERSON_TOKEN)
_CONTEXTUAL_PERSON_COMPONENT = or_(
    _HYPHENATED_PERSON_TOKEN,
    _PERSON_INITIAL,
    _KNOWN_PERSON_TOKEN,
    _UNKNOWN_PERSON_TOKEN,
)
_CONTEXTUAL_PERSON_RULE = rule(
    _CONTEXTUAL_PERSON_COMPONENT,
    _CONTEXTUAL_PERSON_COMPONENT.optional(),
    _CONTEXTUAL_PERSON_COMPONENT.optional(),
)


@dataclass(frozen=True)
class _DetectedPii:
    start: int
    end: int
    kind: str
    value: str
    priority: int


@dataclass
class PiiRedactionContext:
    """Request-local соответствия значений стабильным маркерам."""

    _aliases_by_value: dict[tuple[str, str], str] = field(default_factory=dict)
    _counters: dict[str, int] = field(default_factory=dict)

    @staticmethod
    def _value_key(kind: str, value: str) -> tuple[str, str]:
        normalized = value.casefold() if kind in {EMAIL_KIND, PERSON_KIND} else value
        return kind, normalized

    def alias_for(self, kind: str, value: str) -> str:
        key = self._value_key(kind, value)
        if alias := self._aliases_by_value.get(key):
            return alias

        index = self._counters.get(kind, 0) + 1
        self._counters[kind] = index
        alias = f'[{_PLACEHOLDER_LABELS[kind]}_{index}]'
        self._aliases_by_value[key] = alias
        return alias

    def reserve_aliases(self, value: Any) -> None:
        """Не переиспользует номера маркеров, уже имеющиеся во входе."""

        if isinstance(value, str):
            for match in _PLACEHOLDER_PATTERN.finditer(value):
                kind = _PLACEHOLDER_KINDS_BY_LABEL[match.group('label')]
                index = int(match.group('index'))
                self._counters[kind] = max(self._counters.get(kind, 0), index)
            return
        if isinstance(value, Mapping):
            for item in value.values():
                self.reserve_aliases(item)
            return
        if isinstance(value, (list, tuple)):
            for item in value:
                self.reserve_aliases(item)


class PiiRedactor:
    """Каскад строгих правил, морфологии Yargy и локального Natasha NER."""

    def __init__(self) -> None:
        self._segmenter = Segmenter()
        self._ner_tagger = NewsNERTagger(NewsEmbedding())
        with warnings.catch_warnings():
            warnings.filterwarnings(
                'ignore',
                message=r'pkg_resources is deprecated as an API.*',
                category=UserWarning,
                module=r'pymorphy2\.analyzer',
            )
            self._contextual_person_parser = Parser(_CONTEXTUAL_PERSON_RULE)

    @staticmethod
    def _regex_entities(text: str) -> list[_DetectedPii]:
        entities = [
            *(
                _DetectedPii(match.start(), match.end(), EMAIL_KIND, match.group(), 100)
                for match in _EMAIL_PATTERN.finditer(text)
            ),
            *(
                _DetectedPii(match.start(), match.end(), PHONE_KIND, match.group(), 90)
                for match in _PHONE_PATTERN.finditer(text)
            ),
            *(
                _DetectedPii(match.start(), match.end(), SNILS_KIND, match.group(), 90)
                for match in _SNILS_PATTERN.finditer(text)
            ),
        ]
        entities.extend(
            _DetectedPii(
                match.start('value'),
                match.end('value'),
                PHONE_KIND,
                match.group('value'),
                90,
            )
            for match in _CONTEXTUAL_PHONE_PATTERN.finditer(text)
        )
        entities.extend(
            _DetectedPii(
                match.start('value'),
                match.end('value'),
                PASSPORT_KIND,
                match.group('value'),
                90,
            )
            for match in _PASSPORT_PATTERN.finditer(text)
        )
        entities.extend(
            _DetectedPii(
                match.start('value'),
                match.end('value'),
                PERSON_KIND,
                match.group('value'),
                40,
            )
            for match in _RUSSIAN_FULL_NAME_PATTERN.finditer(text)
        )
        return entities

    def _person_entities(self, text: str) -> tuple[list[_DetectedPii], int]:
        document = Doc(text)
        document.segment(self._segmenter)
        document.tag_ner(self._ner_tagger)
        candidates = [span for span in document.spans if span.type == 'PER']
        entities = [
            _DetectedPii(span.start, span.stop, PERSON_KIND, span.text, 10)
            for span in candidates
            if (
                span.text.casefold() not in _SAFE_PERSON_ENTITIES
                and (
                    len(span.text.split()) >= 2
                    or _SELF_IDENTIFICATION_PREFIX.search(text[:span.start]) is not None
                )
            )
        ]
        return entities, len(candidates)

    def _is_standalone_person(self, value: str) -> bool:
        """Проверяет редкое имя, которое морфологический словарь не знает."""

        title_cased = value.title()
        document = Doc(title_cased)
        document.segment(self._segmenter)
        document.tag_ner(self._ner_tagger)
        return any(
            span.type == 'PER' and span.start == 0 and span.stop == len(title_cased)
            for span in document.spans
        )

    def _contextual_person_entities(self, text: str) -> list[_DetectedPii]:
        """Извлекает ФИО после узких маркеров самоидентификации."""

        entities: list[_DetectedPii] = []
        for marker_pattern in (
            _EXPLICIT_PERSON_MARKER_PATTERN,
            _I_AM_PERSON_MARKER_PATTERN,
        ):
            for marker in marker_pattern.finditer(text):
                opening = _NAME_OPENING_DELIMITER_PATTERN.match(text, marker.end())
                value_start = opening.end() if opening is not None else marker.end()
                suffix = text[value_start:]

                match = self._contextual_person_parser.find(suffix)
                if match is not None and match.span.start == 0:
                    value_end = value_start + match.span.stop
                else:
                    fallback = _FALLBACK_PERSON_COMPONENT_PATTERN.match(
                        text,
                        value_start,
                    )
                    if fallback is None or not self._is_standalone_person(
                        fallback.group()
                    ):
                        continue
                    value_end = fallback.end()

                entities.append(
                    _DetectedPii(
                        value_start,
                        value_end,
                        PERSON_KIND,
                        text[value_start:value_end],
                        30,
                    )
                )
        return entities

    @staticmethod
    def _without_overlaps(entities: list[_DetectedPii]) -> list[_DetectedPii]:
        selected: list[_DetectedPii] = []
        for entity in sorted(
            entities,
            key=lambda item: (-item.priority, -(item.end - item.start), item.start),
        ):
            if any(
                entity.start < existing.end and existing.start < entity.end
                for existing in selected
            ):
                continue
            selected.append(entity)
        return sorted(selected, key=lambda item: item.start)

    def redact(self, text: str, context: PiiRedactionContext) -> str:
        if not text:
            return text

        regex_entities = self._regex_entities(text)
        contextual_entities = self._contextual_person_entities(text)
        person_entities, natasha_candidate_count = self._person_entities(text)
        entities = self._without_overlaps(
            [*regex_entities, *contextual_entities, *person_entities]
        )

        if regex_entities or contextual_entities or natasha_candidate_count:
            type_counts: dict[str, int] = {}
            for entity in entities:
                label = _PLACEHOLDER_LABELS[entity.kind]
                type_counts[label] = type_counts.get(label, 0) + 1
            types_summary = ', '.join(
                f'{label}={count}' for label, count in sorted(type_counts.items())
            ) or 'нет'
            logger.info(
                'Проверка ПДн: строгие правила=%d, Yargy=%d, '
                'Natasha PER=%d, принято фильтром=%d, отклонено=%d, '
                'заменено=%d, типы: %s.',
                len(regex_entities),
                len(contextual_entities),
                natasha_candidate_count,
                len(person_entities),
                natasha_candidate_count - len(person_entities),
                len(entities),
                types_summary,
            )

        if not entities:
            return text

        parts: list[str] = []
        cursor = 0
        for entity in entities:
            parts.append(text[cursor:entity.start])
            parts.append(context.alias_for(entity.kind, entity.value))
            cursor = entity.end
        parts.append(text[cursor:])
        return ''.join(parts)


_current_context: ContextVar[PiiRedactionContext | None] = ContextVar(
    'pii_redaction_context',
    default=None,
)
_redactor = PiiRedactor()


@contextmanager
def pii_redaction_scope() -> Iterator[PiiRedactionContext]:
    """Создаёт изолированное хранилище маркеров для одного LLM-запроса."""

    context = PiiRedactionContext()
    token = _current_context.set(context)
    try:
        yield context
    finally:
        _current_context.reset(token)


def redact_pii_text(
    text: str,
    context: PiiRedactionContext | None = None,
) -> str:
    """Возвращает обезличенный текст, не выполняя внешних вызовов."""

    active_context = context or _current_context.get() or PiiRedactionContext()
    return _redactor.redact(text, active_context)


def redact_pii_value(
    value: Any,
    context: PiiRedactionContext | None = None,
) -> Any:
    """Рекурсивно очищает все строковые значения структуры запроса."""

    active_context = context or _current_context.get() or PiiRedactionContext()
    if isinstance(value, str):
        return redact_pii_text(value, active_context)
    if isinstance(value, Mapping):
        return {
            key: redact_pii_value(item, active_context)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_pii_value(item, active_context) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_pii_value(item, active_context) for item in value)
    return value


def neutralize_pii_placeholders(text: str) -> tuple[str, dict[str, int]]:
    """Заменяет случайно выведенные моделью маркеры нейтральными фразами."""

    type_counts: dict[str, int] = {}

    def replace(match: re.Match[str]) -> str:
        label = match.group('label')
        kind = _PLACEHOLDER_KINDS_BY_LABEL[label]
        type_counts[label] = type_counts.get(label, 0) + 1
        return _PII_PLACEHOLDER_SPECS[kind].neutral_text

    return _PLACEHOLDER_PATTERN.sub(replace, text), type_counts
