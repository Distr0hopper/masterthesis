import uuid
from typing import Protocol


class FavoritesRepository(Protocol):
    async def add(self, user_id: uuid.UUID, component_name: str) -> None:
        """Idempotent: favoriting twice keeps one favorite."""
        ...

    async def remove(self, user_id: uuid.UUID, component_name: str) -> None: ...

    async def find_favorited_names(self, user_id: uuid.UUID) -> set[str]: ...

    async def delete_by_name(self, component_name: str) -> None:
        """Every user's favorite for this lineage."""
        ...
