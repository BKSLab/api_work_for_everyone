from hmac import compare_digest

from sqladmin.authentication import AuthenticationBackend
from starlette.requests import Request

from core.settings import AppSettings


class MasterKeyAuth(AuthenticationBackend):
    def __init__(self, settings: AppSettings) -> None:
        super().__init__(secret_key=settings.secret_key.get_secret_value())
        self._settings = settings

    async def login(self, request: Request) -> bool:
        form = await request.form()
        username = form.get("username", "")
        password = form.get("password", "")
        if (
            isinstance(username, str)
            and isinstance(password, str)
            and compare_digest(username.encode(), self._settings.admin_login.encode())
            and compare_digest(password.encode(), self._settings.admin_password.get_secret_value().encode())
        ):
            request.session["admin_authenticated"] = True
            return True
        return False

    async def logout(self, request: Request) -> bool:
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        return request.session.get("admin_authenticated", False)
