from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.modules.iam.models import Role, User, UserRole


def get_user_permissions(db: Session, user: User) -> set[str]:
    rows = db.execute(
        select(Role.permissions)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user.id)
    ).scalars()
    permissions: set[str] = set()
    for row in rows:
        permissions.update(row or [])
    return permissions


def permission_covers(granted: str, requested: str) -> bool:
    """Return whether a granted permission covers a requested scope.

    ``*`` covers everything; ``iam.*`` covers ``iam.*`` and concrete scopes
    under ``iam.`` but never the global ``*``; an exact grant covers only
    itself.
    """
    if granted == "*" or granted == requested:
        return True
    return (
        granted.endswith(".*")
        and requested != "*"
        and requested.startswith(granted[:-1])
    )


def permissions_cover(granted: set[str] | frozenset[str], requested: str) -> bool:
    return any(permission_covers(permission, requested) for permission in granted)


def has_permission(db: Session, user: User, code: str) -> bool:
    return permissions_cover(get_user_permissions(db, user), code)


def get_user_site_ids(db: Session, user: User) -> set[int] | None:
    rows = db.execute(
        select(UserRole.scope_type, UserRole.scope_id).where(
            UserRole.user_id == user.id
        )
    ).all()
    if any(scope_type in {"org", "tenant"} for scope_type, _ in rows):
        return None
    return {
        scope_id
        for scope_type, scope_id in rows
        if scope_type == "site" and scope_id is not None
    }
