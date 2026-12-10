import logging
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, status

from dependencies.services import VacanciesServiceDep
from exceptions.repositories import VacanciesRepositoryError
from exceptions.services import VacanciesServiceError
from exceptions.vacancies import VacancyNotFoundError
from schemas.vacancy_assistant import (
    AssistantQuestionnaireRequestSchema,
    AssistantTextResponseSchema,
    QuestionnaireResponseSchema,
)

router = APIRouter(
    responses={
        401: {
            "description": "API-ключ недействителен.",
            "content": {
                "application/json": {
                    "example": {"detail": "API-ключ отсутствует или недействителен."}
                }
            },
        },
        403: {
            "description": "API-ключ просрочен или деактивирован.",
            "content": {
                "application/json": {"example": {"detail": "API-ключ с префиксом 'wfe_a1b2c3d4' истёк."}}
            },
        },
        404: {
            "description": "Вакансия с указанным ID не найдена.",
            "content": {
                "application/json": {
                    "example": {"detail": "Вакансия с ID '12345' не найдена. Проверьте корректность ID."}
                }
            },
        },
        500: {
            "description": "Внутренняя ошибка сервера или ошибка обращения к LLM.",
            "content": {
                "application/json": {
                    "example": {"detail": "Ошибка при обработке вакансий. Подробности: Не удалось обработать данные."}
                },
                "text/plain": {"example": "Internal Server Error"},
            },
        },
    }
)
logger = logging.getLogger(__name__)

QUESTIONNAIRE_EXAMPLE = {
    "questions_count": 5,
    "questions": [
        {"id": 1, "text": "Расскажите о своём опыте.", "required": True},
        {"id": 2, "text": "Какими инструментами вы пользовались?", "required": True},
        {"id": 3, "text": "Какие задачи вам интересны?", "required": True},
        {"id": 4, "text": "Приведите пример сложной рабочей задачи.", "required": False},
        {"id": 5, "text": "Какой формат работы вам подходит?", "required": False},
    ],
}


@router.post(
    path="/cover-letter/questionnaire/{vacancy_id}",
    status_code=status.HTTP_200_OK,
    summary="Анкета для сопроводительного письма",
    description=(
        "Генерирует персонализированную анкету (5–7 вопросов) на основе данных вакансии. "
        "Ответы на анкету передаются в POST /api/v1/assistant/cover-letter/by-questionnaire/{vacancy_id} "
        "для получения персонализированного письма."
    ),
    operation_id="gen_letter_questionnaire_api_v1_assistant_cover_letter_questionnaire__vacancy_id__post",
    response_description="Анкета для составления сопроводительного письма",
    responses={
        200: {
            "description": "Анкета успешно сгенерирована.",
            "content": {"application/json": {"example": QUESTIONNAIRE_EXAMPLE}},
        },
    },
    response_model=QuestionnaireResponseSchema,
)
async def gen_letter_questionnaire(
    service: VacanciesServiceDep,
    vacancy_id: Annotated[str, Path(description="Уникальный идентификатор вакансии.")],
    user_id: Annotated[str | None, Query(description="Идентификатор пользователя.")] = None,
) -> QuestionnaireResponseSchema:
    """Генерирует анкету для составления персонализированного сопроводительного письма.

    Args:
        service: Зависимость, предоставляющая доступ к бизнес-логике.
        vacancy_id: Уникальный идентификатор вакансии.
        user_id: Идентификатор пользователя.

    Returns:
        Объект QuestionnaireResponseSchema с вопросами анкеты.

    Raises:
        HTTPException: 404, если вакансия не найдена; 500 при внутренней ошибке.
    """
    logger.info("🚀 Запрос POST /assistant/cover-letter/questionnaire/%s.", vacancy_id)
    try:
        result = await service.gen_letter_questionnaire(vacancy_id=vacancy_id, user_id=user_id)
        logger.info("✅ Успешная генерация анкеты (письмо). ID вакансии: %s.", vacancy_id)
        return result
    except (VacancyNotFoundError, VacanciesServiceError, VacanciesRepositoryError) as error:
        logger.error(
            "❌ Ошибка при генерации анкеты (письмо). ID вакансии: %s. Детали: %s",
            vacancy_id,
            error,
        )
        raise HTTPException(status_code=error.status_code, detail=error.detail)


@router.post(
    path="/resume-tips/questionnaire/{vacancy_id}",
    status_code=status.HTTP_200_OK,
    summary="Анкета для рекомендаций по резюме",
    description=(
        "Генерирует персонализированную анкету (5–7 вопросов) на основе данных вакансии. "
        "Ответы на анкету передаются в POST /api/v1/assistant/resume-tips/by-questionnaire/{vacancy_id} "
        "для получения персонализированных рекомендаций."
    ),
    operation_id="gen_resume_questionnaire_api_v1_assistant_resume_tips_questionnaire__vacancy_id__post",
    response_description="Анкета для подготовки рекомендаций по резюме",
    responses={
        200: {
            "description": "Анкета успешно сгенерирована.",
            "content": {"application/json": {"example": QUESTIONNAIRE_EXAMPLE}},
        },
    },
    response_model=QuestionnaireResponseSchema,
)
async def gen_resume_questionnaire(
    service: VacanciesServiceDep,
    vacancy_id: Annotated[str, Path(description="Уникальный идентификатор вакансии.")],
    user_id: Annotated[str | None, Query(description="Идентификатор пользователя.")] = None,
) -> QuestionnaireResponseSchema:
    """Генерирует анкету для составления персонализированных рекомендаций по резюме.

    Args:
        service: Зависимость, предоставляющая доступ к бизнес-логике.
        vacancy_id: Уникальный идентификатор вакансии.
        user_id: Идентификатор пользователя.

    Returns:
        Объект QuestionnaireResponseSchema с вопросами анкеты.

    Raises:
        HTTPException: 404, если вакансия не найдена; 500 при внутренней ошибке.
    """
    logger.info("🚀 Запрос POST /assistant/resume-tips/questionnaire/%s.", vacancy_id)
    try:
        result = await service.gen_resume_questionnaire(vacancy_id=vacancy_id, user_id=user_id)
        logger.info("✅ Успешная генерация анкеты (резюме). ID вакансии: %s.", vacancy_id)
        return result
    except (VacancyNotFoundError, VacanciesServiceError, VacanciesRepositoryError) as error:
        logger.error(
            "❌ Ошибка при генерации анкеты (резюме). ID вакансии: %s. Детали: %s",
            vacancy_id,
            error,
        )
        raise HTTPException(status_code=error.status_code, detail=error.detail)


@router.post(
    path="/cover-letter/{vacancy_id}",
    status_code=status.HTTP_200_OK,
    summary="Шаблон сопроводительного письма",
    description=(
        "Генерирует шаблон сопроводительного письма и краткий совет на основе данных вакансии. "
        "Для получения персонализированного письма сначала получите анкету через "
        "GET /cover-letter/questionnaire/{vacancy_id}, заполните её и передайте в "
        "POST /cover-letter/by-questionnaire/{vacancy_id}."
    ),
    operation_id="gen_cover_letter_by_vacancy_api_v1_assistant_cover_letter__vacancy_id__post",
    response_description="Шаблон сопроводительного письма в HTML",
    responses={
        200: {
            "description": "Шаблон письма успешно сгенерирован.",
            "content": {
                "application/json": {"example": {"result": "<p>Здравствуйте! Хочу откликнуться на вашу вакансию.</p>"}},
            },
        },
    },
    response_model=AssistantTextResponseSchema,
)
async def gen_cover_letter_by_vacancy(
    service: VacanciesServiceDep,
    vacancy_id: Annotated[str, Path(description="Уникальный идентификатор вакансии.")],
    user_id: Annotated[str | None, Query(description="Идентификатор пользователя.")] = None,
) -> AssistantTextResponseSchema:
    """Генерирует шаблон сопроводительного письма на основе данных вакансии.

    Args:
        service: Зависимость, предоставляющая доступ к бизнес-логике.
        vacancy_id: Уникальный идентификатор вакансии.
        user_id: Идентификатор пользователя.

    Returns:
        Объект AssistantTextResponseSchema с HTML-текстом шаблона и совета.

    Raises:
        HTTPException: 404, если вакансия не найдена; 500 при внутренней ошибке.
    """
    logger.info("🚀 Запрос POST /assistant/cover-letter/%s.", vacancy_id)
    try:
        result = await service.gen_cover_letter_by_vacancy(vacancy_id=vacancy_id, user_id=user_id)
        logger.info("✅ Успешная генерация шаблона письма. ID вакансии: %s.", vacancy_id)
        return AssistantTextResponseSchema(result=result)
    except (VacancyNotFoundError, VacanciesServiceError, VacanciesRepositoryError) as error:
        logger.error(
            "❌ Ошибка при генерации шаблона письма. ID вакансии: %s. Детали: %s",
            vacancy_id,
            error,
        )
        raise HTTPException(status_code=error.status_code, detail=error.detail)


@router.post(
    path="/resume-tips/{vacancy_id}",
    status_code=status.HTTP_200_OK,
    summary="Рекомендации по резюме",
    description=(
        "Генерирует рекомендации по составлению резюме под конкретную вакансию. "
        "Для получения персонализированных рекомендаций сначала получите анкету через "
        "GET /resume-tips/questionnaire/{vacancy_id}, заполните её и передайте в "
        "POST /resume-tips/by-questionnaire/{vacancy_id}."
    ),
    operation_id="gen_resume_tips_by_vacancy_api_v1_assistant_resume_tips__vacancy_id__post",
    response_description="Рекомендации по подготовке резюме в HTML",
    responses={
        200: {
            "description": "Рекомендации по резюме успешно сгенерированы.",
            "content": {
                "application/json": {"example": {"result": "<p>Укажите опыт работы с клиентами.</p>"}},
            },
        },
    },
    response_model=AssistantTextResponseSchema,
)
async def gen_resume_tips_by_vacancy(
    service: VacanciesServiceDep,
    vacancy_id: Annotated[str, Path(description="Уникальный идентификатор вакансии.")],
    user_id: Annotated[str | None, Query(description="Идентификатор пользователя.")] = None,
) -> AssistantTextResponseSchema:
    """Генерирует рекомендации по составлению резюме на основе данных вакансии.

    Args:
        service: Зависимость, предоставляющая доступ к бизнес-логике.
        vacancy_id: Уникальный идентификатор вакансии.
        user_id: Идентификатор пользователя.

    Returns:
        Объект AssistantTextResponseSchema с HTML-текстом рекомендаций.

    Raises:
        HTTPException: 404, если вакансия не найдена; 500 при внутренней ошибке.
    """
    logger.info("🚀 Запрос POST /assistant/resume-tips/%s.", vacancy_id)
    try:
        result = await service.gen_resume_tips_by_vacancy(vacancy_id=vacancy_id, user_id=user_id)
        logger.info("✅ Успешная генерация рекомендаций по резюме. ID вакансии: %s.", vacancy_id)
        return AssistantTextResponseSchema(result=result)
    except (VacancyNotFoundError, VacanciesServiceError, VacanciesRepositoryError) as error:
        logger.error(
            "❌ Ошибка при генерации рекомендаций по резюме. ID вакансии: %s. Детали: %s",
            vacancy_id,
            error,
        )
        raise HTTPException(status_code=error.status_code, detail=error.detail)


@router.post(
    path="/cover-letter/by-questionnaire/{vacancy_id}",
    status_code=status.HTTP_200_OK,
    summary="Персонализированное сопроводительное письмо",
    description=(
        "Генерирует персонализированное сопроводительное письмо на основе ответов "
        "соискателя на анкету и данных вакансии. "
        "Анкету предварительно нужно получить через POST /api/v1/assistant/cover-letter/questionnaire/{vacancy_id}."
    ),
    operation_id="gen_cover_letter_by_questionnaire_api_v1_assistant_cover_letter_by_questionnaire__vacancy_id__post",
    response_description="Персонализированное сопроводительное письмо в HTML",
    responses={
        200: {
            "description": "Персонализированное письмо успешно сгенерировано.",
            "content": {
                "application/json": {"example": {"result": "<p>Мой опыт консультирования клиентов подходит для этой должности.</p>"}},
            },
        },
    },
    response_model=AssistantTextResponseSchema,
)
async def gen_cover_letter_by_questionnaire(
    data: AssistantQuestionnaireRequestSchema,
    service: VacanciesServiceDep,
    vacancy_id: Annotated[str, Path(description="Уникальный идентификатор вакансии.")],
    user_id: Annotated[str | None, Query(description="Идентификатор пользователя.")] = None,
) -> AssistantTextResponseSchema:
    """Генерирует персонализированное сопроводительное письмо на основе анкеты.

    Args:
        data: Список ответов соискателя на вопросы анкеты.
        service: Зависимость, предоставляющая доступ к бизнес-логике.
        vacancy_id: Уникальный идентификатор вакансии.
        user_id: Идентификатор пользователя.

    Returns:
        Объект AssistantTextResponseSchema с HTML-текстом готового письма.

    Raises:
        HTTPException: 404, если вакансия не найдена; 500 при внутренней ошибке.
    """
    logger.info(
        "🚀 Запрос POST /assistant/cover-letter/by-questionnaire/%s. Количество ответов: %d.",
        vacancy_id,
        len(data.answers),
    )
    try:
        answers = [answer.model_dump() for answer in data.answers]
        result = await service.gen_cover_letter_by_questionnaire(
            vacancy_id=vacancy_id, answers=answers, user_id=user_id
        )
        logger.info(
            "✅ Успешная генерация персонализированного письма. ID вакансии: %s.", vacancy_id
        )
        return AssistantTextResponseSchema(result=result)
    except (VacancyNotFoundError, VacanciesServiceError, VacanciesRepositoryError) as error:
        logger.error(
            "❌ Ошибка при генерации персонализированного письма. ID вакансии: %s. Детали: %s",
            vacancy_id,
            error,
        )
        raise HTTPException(status_code=error.status_code, detail=error.detail)


@router.post(
    path="/resume-tips/by-questionnaire/{vacancy_id}",
    status_code=status.HTTP_200_OK,
    summary="Персонализированные рекомендации по резюме",
    description=(
        "Генерирует персонализированные рекомендации по составлению резюме на основе "
        "ответов соискателя на анкету и данных вакансии. "
        "Анкету предварительно нужно получить через POST /api/v1/assistant/resume-tips/questionnaire/{vacancy_id}."
    ),
    operation_id="gen_resume_tips_by_questionnaire_api_v1_assistant_resume_tips_by_questionnaire__vacancy_id__post",
    response_description="Персонализированные рекомендации по резюме в HTML",
    responses={
        200: {
            "description": "Персонализированные рекомендации успешно сгенерированы.",
            "content": {
                "application/json": {"example": {"result": "<p>Опишите опыт консультирования клиентов и приведите пример.</p>"}},
            },
        },
    },
    response_model=AssistantTextResponseSchema,
)
async def gen_resume_tips_by_questionnaire(
    data: AssistantQuestionnaireRequestSchema,
    service: VacanciesServiceDep,
    vacancy_id: Annotated[str, Path(description="Уникальный идентификатор вакансии.")],
    user_id: Annotated[str | None, Query(description="Идентификатор пользователя.")] = None,
) -> AssistantTextResponseSchema:
    """Генерирует персонализированные рекомендации по резюме на основе анкеты.

    Args:
        data: Список ответов соискателя на вопросы анкеты.
        service: Зависимость, предоставляющая доступ к бизнес-логике.
        vacancy_id: Уникальный идентификатор вакансии.
        user_id: Идентификатор пользователя.

    Returns:
        Объект AssistantTextResponseSchema с HTML-текстом персонализированных рекомендаций.

    Raises:
        HTTPException: 404, если вакансия не найдена; 500 при внутренней ошибке.
    """
    logger.info(
        "🚀 Запрос POST /assistant/resume-tips/by-questionnaire/%s. Количество ответов: %d.",
        vacancy_id,
        len(data.answers),
    )
    try:
        answers = [answer.model_dump() for answer in data.answers]
        result = await service.gen_resume_tips_by_questionnaire(
            vacancy_id=vacancy_id, answers=answers, user_id=user_id
        )
        logger.info(
            "✅ Успешная генерация персонализированных рекомендаций. ID вакансии: %s.", vacancy_id
        )
        return AssistantTextResponseSchema(result=result)
    except (VacancyNotFoundError, VacanciesServiceError, VacanciesRepositoryError) as error:
        logger.error(
            "❌ Ошибка при генерации персонализированных рекомендаций. ID вакансии: %s. Детали: %s",
            vacancy_id,
            error,
        )
        raise HTTPException(status_code=error.status_code, detail=error.detail)
