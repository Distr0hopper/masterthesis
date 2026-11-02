import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.dto.common import ErrorResponse
from app.api.dto.user import UpdateUserRequestDto, UserProfileDto, UserResponseDto
from app.api.transformer.user_transformer import UserTransformer
from app.application.service.auth_service import AuthService
from app.application.service.users_service import UsersService
from app.domain.models.user import User

router = APIRouter(prefix="/users", tags=["users"])


@router.get(
    "/me",
    response_model=UserResponseDto,
    responses={status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Missing or invalid credentials"}},
)
async def me(current_user: Annotated[User, Depends(AuthService.get_current_user)]) -> UserResponseDto:
    return UserTransformer.to_user_response(current_user)


@router.patch(
    "/me",
    response_model=UserResponseDto,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Missing or invalid credentials"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse, "description": "Request validation failed"},
    },
)
async def update_me(
    dto: UpdateUserRequestDto,
    current_user: Annotated[User, Depends(AuthService.get_current_user)],
    users_service: Annotated[UsersService, Depends(UsersService.get_service)],
) -> UserResponseDto:
    updated = UserTransformer.apply_update_dto(current_user, dto)
    saved = await users_service.update_user(updated)
    return UserTransformer.to_user_response(saved)


# after /me, so "me" never reaches this route as an id
@router.get(
    "/{user_id}",
    response_model=UserProfileDto,
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "No such user"}},
)
async def get_profile(
    user_id: uuid.UUID,
    users_service: Annotated[UsersService, Depends(UsersService.get_service)],
) -> UserProfileDto:
    """A user's public profile - whom to contact about a component they created. Their
    published components are GET /components?createdBy={user_id}."""
    return UserTransformer.to_profile(await users_service.get_user(user_id))
