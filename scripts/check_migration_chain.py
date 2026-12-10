"""Fail CI when Alembic revisions stop forming one complete linear chain."""

from __future__ import annotations

from pathlib import Path

from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[1]


def validate_migration_chain() -> tuple[str, int]:
    scripts = ScriptDirectory(str(ROOT / "alembic"))
    heads = scripts.get_heads()
    bases = scripts.get_bases()
    revisions = {revision.revision: revision for revision in scripts.walk_revisions()}

    if len(heads) != 1:
        raise RuntimeError(f"expected one Alembic head, found {heads}")
    if len(bases) != 1:
        raise RuntimeError(f"expected one Alembic base, found {bases}")

    visited: set[str] = set()
    current: str | None = heads[0]
    while current is not None:
        if current in visited:
            raise RuntimeError(f"migration cycle detected at {current}")
        revision = revisions.get(current)
        if revision is None:
            raise RuntimeError(f"migration {current} references a missing revision")
        visited.add(current)
        parent = revision.down_revision
        if parent is not None and not isinstance(parent, str):
            raise RuntimeError(f"migration {current} creates a branch or merge: {parent}")
        current = parent

    missing = sorted(set(revisions) - visited)
    if missing:
        raise RuntimeError(f"revisions are disconnected from head {heads[0]}: {missing}")
    if bases[0] not in visited:
        raise RuntimeError(f"base {bases[0]} is not reachable from head {heads[0]}")
    return heads[0], len(visited)


if __name__ == "__main__":
    head, count = validate_migration_chain()
    print(f"Alembic migration chain OK: {count} revisions, head={head}")
