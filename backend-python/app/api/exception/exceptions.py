from app.api.dto.component import ComponentCreatorDto


class ForbiddenException(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)


class RepoPackagedByOtherUserException(ForbiddenException):
    """The repo is already packaged as a tool the caller cannot see - a 403 that still names
    the owner, so the caller knows whom to contact instead of packaging it twice."""

    def __init__(self, owner: ComponentCreatorDto | None) -> None:
        super().__init__("This repository is already packaged as another user's tool")
        self.owner = owner
