from pathlib import Path

from fastapi import FastAPI
from sqladmin import Admin
from sqlalchemy.ext.asyncio import AsyncEngine

from core.settings import get_settings

from .auth import MasterKeyAuth
from .views import (
    ApiKeyAdmin,
    AssistantSessionAdmin,
    FavoriteEventAdmin,
    SearchEventAdmin,
    StatsView,
    UserFavoritesView,
)

_TEMPLATES_DIR = str(Path(__file__).parent.parent / "templates")


def create_admin(app: FastAPI, engine: AsyncEngine) -> Admin:
    """Подключает административную панель и её представления."""
    settings = get_settings()

    admin = Admin(
        app=app,
        engine=engine,
        authentication_backend=MasterKeyAuth(settings.app),
        title="Работа для всех — Admin",
        base_url="/admin",
        templates_dir=_TEMPLATES_DIR,
    )
    admin.add_view(ApiKeyAdmin)
    admin.add_view(FavoriteEventAdmin)
    admin.add_view(AssistantSessionAdmin)
    admin.add_view(SearchEventAdmin)

    UserFavoritesView.engine = engine
    admin.add_base_view(UserFavoritesView)

    StatsView.engine = engine
    admin.add_base_view(StatsView)

    return admin
