import re

from sqlalchemy import (
    Float,
    and_,
    case,
    exists,
    false,
    func,
    literal,
    or_,
    select,
    union_all,
)
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.sql.selectable import CTE, Select

from db.models.vacancies import (
    VACANCY_SEARCH_CONFIG,
    VACANCY_SEARCH_DESCRIPTION,
    VACANCY_SEARCH_TITLE,
    VACANCY_SEARCH_VECTOR,
    VACANCY_TITLE_VECTOR,
    Vacancies,
)

_YO_FOLD = str.maketrans('ёЁ', 'еЕ')
_HYPHENS = str.maketrans('-‐‑–—', '     ')
_MEANINGFUL_STOP_WORD = re.compile(r'\b(?:без|не)\b')
_TECHNICAL_CHARACTERS = re.compile(r'[+#./_:@%\\]')
_FUZZY_WORDS = re.compile(r'[^\W\d_]+(?: [^\W\d_]+){0,2}')
_TOKEN_ALIASES = {
    '1c': '1[cс]',
    '1с': '1[cс]',
    'c++': r'[cс]\+\+',
    'с++': r'[cс]\+\+',
    'c#': '[cс]#',
    'с#': '[cс]#',
}
_QUOTES = {'"': '"', '«': '»', '“': '”'}
_MIN_TRIGRAM_SIMILARITY = 0.5
_MAX_PREFIX_LENGTH = 3


def _literal_pattern(phrase: str) -> str:
    """Строит шаблон фразы с границами слов и допустимыми пробелами."""
    pattern = r'[[:space:]]+'.join(_TOKEN_ALIASES.get(word, re.escape(word)) for word in phrase.split())
    if phrase[0].isalnum():
        pattern = r'\m' + pattern
    elif phrase.startswith('.'):
        pattern = r'(?<![[:alnum:]_])' + pattern
    if phrase[-1].isalnum():
        pattern += r'\M'
    elif phrase.split()[-1] in {'c++', 'с++', 'c#', 'с#'}:
        pattern += r'(?![[:alpha:]_+#])'
    return pattern


def _literal_matches(phrase: str) -> tuple[ColumnElement[bool], ColumnElement[bool]]:
    pattern = _literal_pattern(phrase)
    return VACANCY_SEARCH_TITLE.bool_op('~')(pattern), VACANCY_SEARCH_DESCRIPTION.bool_op('~')(pattern)


def _match_priority(
    keyword: str,
    title_phrase: ColumnElement[bool],
    title_words: ColumnElement[bool],
    description_phrase: ColumnElement[bool],
) -> ColumnElement[int]:
    return case(
        (VACANCY_SEARCH_TITLE == keyword, 0),
        (title_phrase, 1),
        (title_words, 2),
        (description_phrase, 3),
        else_=4,
    )


def _match_rows(
    filters: list[ColumnElement[bool]], priority: ColumnElement[int], relevance: ColumnElement[float],
) -> Select:
    return select(
        Vacancies.id,
        Vacancies.vacancy_source,
        priority.label('priority'),
        relevance.label('relevance'),
    ).where(*filters)


def vacancy_matches(filters: list[ColumnElement[bool]], keyword: str | None) -> CTE:
    """Готовит общий набор совпадений для страницы и счётчиков вакансий."""
    phrase = ' '.join((keyword or '').lower().translate(_YO_FOLD).split())
    quoted = len(phrase) > 1 and _QUOTES.get(phrase[0]) == phrase[-1]
    if quoted:
        phrase = phrase[1:-1].strip()
    if not phrase:
        if quoted:
            filters = [*filters, false()]
        return _match_rows(filters, literal(0), literal(0.0)).cte('vacancy_matches')

    title_phrase, description_phrase = _literal_matches(phrase)
    if quoted or _MEANINGFUL_STOP_WORD.search(phrase):
        return _match_rows(
            [*filters, or_(title_phrase, description_phrase)],
            _match_priority(phrase, title_phrase, title_phrase, description_phrase),
            literal(0.0),
        ).cte('vacancy_matches')

    words = []
    required_literals = []
    for word in phrase.translate(_HYPHENS).split():
        if word in _TOKEN_ALIASES or _TECHNICAL_CHARACTERS.search(word):
            required_literals.append(_literal_matches(word))
        else:
            words.append(word)

    scoped_filters = [*filters, *(or_(title, body) for title, body in required_literals)]
    title_conditions = [title for title, _ in required_literals]
    words_query = ' '.join(words)
    if not words_query:
        if not required_literals:
            scoped_filters = [*filters, or_(title_phrase, description_phrase)]
            title_conditions = [title_phrase]
        return _match_rows(
            scoped_filters,
            _match_priority(phrase, title_phrase, and_(*title_conditions), description_phrase),
            literal(0.0),
        ).cte('vacancy_matches')

    if not required_literals and 2 <= len(words_query) <= _MAX_PREFIX_LENGTH and words_query.isalpha():
        tsquery = func.to_tsquery(VACANCY_SEARCH_CONFIG, f'{words_query}:*')
    else:
        tsquery = func.plainto_tsquery(VACANCY_SEARCH_CONFIG, words_query)
    title_words = and_(VACANCY_TITLE_VECTOR.bool_op('@@')(tsquery), *title_conditions)
    relevance = case(
        (title_words, func.ts_rank_cd(VACANCY_TITLE_VECTOR, tsquery, 1, type_=Float())),
        else_=func.ts_rank_cd(VACANCY_SEARCH_VECTOR, tsquery, 1, type_=Float()),
    )
    primary = _match_rows(
        [*scoped_filters, VACANCY_SEARCH_VECTOR.bool_op('@@')(tsquery)],
        _match_priority(phrase, title_phrase, title_words, description_phrase),
        relevance,
    ).cte('fts_matches')

    # Поддерживаем привычный поиск по части слова, если FTS по словам ничего не нашёл.
    pattern = '%' + words_query.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
    title_substring = VACANCY_SEARCH_TITLE.like(pattern, escape='\\')
    description_substring = VACANCY_SEARCH_DESCRIPTION.like(pattern, escape='\\')
    substring = _match_rows(
        [*scoped_filters, ~exists(select(1).select_from(primary)), or_(title_substring, description_substring)],
        _match_priority(phrase, title_phrase, and_(title_substring, *title_conditions), description_phrase),
        literal(0.0),
    )
    standard = union_all(select(primary), substring).cte('standard_matches')
    if len(phrase) < 5 or not _FUZZY_WORDS.fullmatch(phrase):
        return standard

    # Оператор использует индекс pg_trgm. Проверяем сходство целого слова в названии.
    similarity = func.strict_word_similarity(phrase, VACANCY_SEARCH_TITLE, type_=Float())
    fuzzy = _match_rows(
        [
            *filters,
            ~exists(select(1).select_from(standard)),
            VACANCY_SEARCH_TITLE.bool_op('%>>')(phrase),
            similarity >= _MIN_TRIGRAM_SIMILARITY,
        ],
        literal(5),
        similarity,
    )
    return union_all(select(standard), fuzzy).cte('vacancy_matches')
