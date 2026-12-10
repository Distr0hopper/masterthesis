from datetime import datetime
from typing import Protocol

from app.domain.models.login_code import LoginCode


class LoginCodesRepository(Protocol):
    async def find_latest_by_email(self, email: str) -> LoginCode | None: ...

    async def add(self, login_code: LoginCode) -> LoginCode: ...

    async def delete_by_email(self, email: str) -> None: ...

    async def delete_expired(self, now: datetime) -> int:
        """Delete every code that expired before `now`; returns how many."""
        ...
