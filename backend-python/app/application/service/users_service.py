import uuid
from typing import Annotated

from fastapi import Depends

from app.application.exception.user_exceptions import UserNotFoundError
from app.application.unit_of_work import UnitOfWork
from app.domain.models.user import User
from app.infrastructure.db.unit_of_work import SqlUnitOfWork


class UsersService:
    def __init__(self, uow: UnitOfWork):
        self.uow = uow

    @staticmethod
    def get_service(
        uow: Annotated[UnitOfWork, Depends(SqlUnitOfWork.get_unit_of_work)],
    ) -> "UsersService":
        return UsersService(uow)

    async def get_user(self, user_id: uuid.UUID) -> User:
        user = await self.uow.users.find_by_id(user_id)
        if user is None:
            raise UserNotFoundError(user_id)
        return user

    async def update_user(self, user: User) -> User:
        async with self.uow:
            await self.uow.users.add(user)
            await self.uow.commit()
        return user
