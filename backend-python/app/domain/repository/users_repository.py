import uuid
from typing import Protocol

from app.domain.models.user import User


class UsersRepository(Protocol):
    async def find_by_email(self, email: str) -> User | None: ...

    async def find_by_id(self, user_id: uuid.UUID) -> User | None: ...

    async def add(self, user: User) -> User: ...
