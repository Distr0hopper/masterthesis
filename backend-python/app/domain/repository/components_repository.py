import uuid
from dataclasses import dataclass, field
from typing import Protocol

from app.domain.models.component import Component, ComponentKind, ComponentSource, ComponentStatus
from app.domain.pagination.pagination import PaginatedList


@dataclass
class ComponentListFilter:
    kind: ComponentKind | None = None
    source: ComponentSource | None = None
    domains: list[str] = field(default_factory=list)
    created_by: uuid.UUID | None = None
    exclude_created_by: uuid.UUID | None = None
    favorited_by: uuid.UUID | None = None
    search: str | None = None
    statuses: frozenset[ComponentStatus] | None = None
    drafts_of: uuid.UUID | None = None
    favorites_first_for: uuid.UUID | None = None
    #: lineages left out entirely, every version
    exclude_names: frozenset[str] = frozenset()


class ComponentsRepository(Protocol):
    """Both kinds of the composite, queried uniformly through their shared base row.

    The port the application works against; app.infrastructure.repository holds the SQL
    adapter. Writes only run inside a unit of work and never commit."""

    async def find_all(
        self, statuses: frozenset[ComponentStatus] | None = None, kind: ComponentKind | None = None
    ) -> list[Component]:
        """The latest version of every lineage."""
        ...

    async def find_paginated(
        self, filter: ComponentListFilter, pagination: PaginatedList
    ) -> tuple[list[Component], int]:
        """One page of the latest version per lineage, and how many lineages match."""
        ...

    async def count_versions_by_name(self, names: list[str]) -> dict[str, int]:
        """{name: how many versions the lineage has} for these lineages."""
        ...

    async def find_all_filtered(self, filter: ComponentListFilter) -> list[Component]:
        """find_paginated without the paging - the latest version per name, by name."""
        ...

    async def find_names_with_status(self, names: list[str], statuses: frozenset[ComponentStatus]) -> set[str]:
        """Those of these lineages with at least one version in one of `statuses`."""
        ...

    async def find_by_ids(self, ids: list[uuid.UUID]) -> list[Component]: ...

    async def count_distinct_names(
        self, statuses: frozenset[ComponentStatus] | None = None, kind: ComponentKind | None = None
    ) -> int: ...

    async def count_distinct_contributors(self, statuses: frozenset[ComponentStatus] | None = None) -> int: ...

    async def find_by_id(self, component_id: uuid.UUID) -> Component | None:
        """The component with one composite level loaded - a workflow's steps and the
        components they run."""
        ...

    async def find_by_id_fresh(self, component_id: uuid.UUID) -> Component | None:
        """Same as find_by_id, but repopulates a component already loaded - the reload
        after a write."""
        ...

    async def load_tree(self, root: Component) -> Component:
        """Load the whole composite below `root`; a component reached twice is expanded once."""
        ...

    async def find_ancestors(self, component_id: uuid.UUID) -> list[Component]:
        """Every workflow version nesting this exact version, at any depth, each once - the
        inverse of load_tree ("who runs me?" rather than "what do I run?")."""
        ...

    async def find_versions_by_name(self, name: str) -> list[Component]: ...

    async def find_latest_by_name(self, name: str) -> Component | None: ...

    async def find_tool_by_repo_url(self, repo_url: str) -> Component | None:
        """The newest tool packaged from this repo, however either URL is spelled."""
        ...

    async def rename_lineage(self, old_name: str, new_name: str) -> None:
        """Rename every version of a lineage at once, and the favorites keyed by it."""
        ...

    async def add(self, component: Component) -> Component: ...

    async def add_all(self, components: list[Component]) -> None: ...

    async def delete(self, component: Component) -> None: ...
