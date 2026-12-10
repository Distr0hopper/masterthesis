"""PaginatedList clamps what it is given - the API rejects such values already, the domain
does not rely on that."""

import pytest

from app.domain.pagination.pagination import MAX_LIMIT, PaginatedList


@pytest.mark.parametrize(
    ("limit", "offset", "expected"),
    [
        (10, 20, (10, 20)),
        (0, 0, (1, 0)),
        (MAX_LIMIT + 1, 0, (MAX_LIMIT, 0)),
        (10, -5, (10, 0)),
    ],
)
def test_out_of_range_values_are_clamped(limit: int, offset: int, expected: tuple[int, int]) -> None:
    pagination = PaginatedList(limit=limit, offset=offset)

    assert (pagination.limit, pagination.offset) == expected
