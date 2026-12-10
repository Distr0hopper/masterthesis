"""The domain depends on nothing outside itself: no other layer, and no database code
except the SQLModel entities in domain/models, which are the mapping itself. Repositories
are ports here; their SQL lives in app.infrastructure.repository."""

import ast
from pathlib import Path

import pytest

DOMAIN = Path(__file__).resolve().parents[2] / "app" / "domain"
OTHER_LAYERS = ("app.api", "app.application", "app.infrastructure", "app.jobs")
DATABASE = ("sqlalchemy", "sqlmodel")


def imported_modules(path: Path) -> list[str]:
    modules = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None and node.level == 0:
            modules.append(node.module)
    return modules


def imports_any(module: str, packages: tuple[str, ...]) -> bool:
    return any(module == package or module.startswith(f"{package}.") for package in packages)


@pytest.mark.parametrize("path", sorted(DOMAIN.rglob("*.py")), ids=lambda p: str(p.relative_to(DOMAIN)))
def test_the_domain_imports_no_other_layer(path: Path) -> None:
    assert [m for m in imported_modules(path) if imports_any(m, OTHER_LAYERS)] == []


@pytest.mark.parametrize(
    "path",
    sorted(p for p in DOMAIN.rglob("*.py") if "models" not in p.relative_to(DOMAIN).parts),
    ids=lambda p: str(p.relative_to(DOMAIN)),
)
def test_only_the_entities_touch_the_database_library(path: Path) -> None:
    assert [m for m in imported_modules(path) if imports_any(m, DATABASE)] == []
