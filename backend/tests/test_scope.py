from induhub.core.scope import (
    ScopeContext,
    apply_asset_scope,
    apply_device_scope,
    resolve_asset_subtree,
    resolve_scope,
)
from induhub.modules.asset.models import AssetType
from induhub.modules.device.models import Device
from induhub.modules.iam.models import User, UserRole
from induhub.modules.site.models import Asset
from induhub.modules.tenant.models import Tenant


def _group_type_id(db, tenant_id):
    asset_type = (
        db.query(AssetType)
        .filter_by(tenant_id=tenant_id, code="group")
        .first()
    )
    if asset_type is None:
        asset_type = AssetType(tenant_id=tenant_id, code="group", name="Group")
        db.add(asset_type)
        db.flush()
    return asset_type.id


def _asset(db, tenant_id, site_id, code, parent_id=None):
    asset = Asset(
        tenant_id=tenant_id,
        site_id=site_id,
        parent_id=parent_id,
        code=code,
        name=code,
        type_id=_group_type_id(db, tenant_id),
    )
    db.add(asset)
    db.flush()
    return asset


def test_tenant_scope_covers_whole_tenant(db, admin):
    scope = resolve_scope(db, admin)
    assert scope.tenant_id == admin.tenant_id
    assert scope.site_ids is None
    assert scope.asset_ids is None
    assert scope.device_ids is None


def test_site_scope_limits_devices(db, admin):
    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = "site"
    relation.scope_id = 7
    db.commit()
    scope = resolve_scope(db, admin)
    assert scope.site_ids == frozenset({7})
    query = apply_device_scope(db.query(Device), scope)
    assert "site_id IN" in str(query.statement)


def test_asset_subtree_returns_descendants(db, admin):
    root = _asset(db, admin.tenant_id, 1, "A")
    child = _asset(db, admin.tenant_id, 1, "B", parent_id=root.id)
    db.commit()
    assert resolve_asset_subtree(db, admin.tenant_id, root.id) == frozenset(
        {root.id, child.id}
    )


def test_platform_user_has_platform_scope(db):
    user = User(username="platform", password_hash="x", status="active")
    db.add(user)
    db.flush()
    assert user.tenant_id is None
    scope = resolve_scope(db, user)
    assert scope == ScopeContext(tenant_id=None)


def test_multiple_scopes_are_unioned_with_or(db, admin):
    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    role_id = relation.role_id
    db.delete(relation)
    db.add_all(
        [
            UserRole(
                tenant_id=admin.tenant_id,
                user_id=admin.id,
                role_id=role_id,
                scope_type="site",
                scope_id=7,
            ),
            UserRole(
                tenant_id=admin.tenant_id,
                user_id=admin.id,
                role_id=role_id,
                scope_type="device",
                scope_id=42,
            ),
        ]
    )
    db.commit()
    scope = resolve_scope(db, admin)
    assert scope.site_ids == frozenset({7})
    assert scope.device_ids == frozenset({42})
    statement = str(apply_device_scope(db.query(Device), scope).statement)
    assert "site_id IN" in statement
    assert "device.id IN" in statement
    assert " OR " in statement


def test_unknown_scope_type_is_denied(db, admin):
    _asset(db, admin.tenant_id, 1, "A1")
    db.add(
        Device(
            tenant_id=admin.tenant_id,
            site_id=1,
            product_id=1,
            code="D1",
            name="D1",
        )
    )
    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = "group"
    relation.scope_id = 3
    db.commit()
    scope = resolve_scope(db, admin)
    assert scope.tenant_id == admin.tenant_id
    assert scope.site_ids == frozenset()
    assert scope.asset_ids == frozenset()
    assert scope.device_ids == frozenset()
    assert apply_device_scope(db.query(Device), scope).all() == []
    assert apply_asset_scope(db.query(Asset), scope).all() == []


def test_user_without_roles_is_denied(db, admin):
    user = User(
        tenant_id=admin.tenant_id,
        username="noroles",
        password_hash="x",
        status="active",
    )
    db.add(user)
    _asset(db, admin.tenant_id, 1, "A2")
    db.add(
        Device(
            tenant_id=admin.tenant_id,
            site_id=1,
            product_id=1,
            code="D2",
            name="D2",
        )
    )
    db.commit()
    scope = resolve_scope(db, user)
    assert scope.tenant_id == admin.tenant_id
    assert scope.site_ids == frozenset()
    assert scope.asset_ids == frozenset()
    assert scope.device_ids == frozenset()
    assert apply_device_scope(db.query(Device), scope).all() == []
    assert apply_asset_scope(db.query(Asset), scope).all() == []


def test_apply_device_scope_filters_rows(db, admin):
    in_scope = Device(
        tenant_id=admin.tenant_id,
        site_id=7,
        product_id=1,
        code="D1",
        name="D1",
    )
    out_of_scope = Device(
        tenant_id=admin.tenant_id,
        site_id=8,
        product_id=1,
        code="D2",
        name="D2",
    )
    db.add_all([in_scope, out_of_scope])
    db.commit()
    scope = ScopeContext(tenant_id=admin.tenant_id, site_ids=frozenset({7}))
    rows = apply_device_scope(db.query(Device), scope).all()
    assert [row.id for row in rows] == [in_scope.id]


def test_apply_asset_scope_filters_rows(db, admin):
    root = _asset(db, admin.tenant_id, 1, "R")
    child = _asset(db, admin.tenant_id, 1, "C", parent_id=root.id)
    other_site = _asset(db, admin.tenant_id, 2, "O")
    db.add_all([child, other_site])
    db.commit()
    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = "asset"
    relation.scope_id = root.id
    db.commit()
    scope = resolve_scope(db, admin)
    rows = apply_asset_scope(db.query(Asset), scope).all()
    assert {row.id for row in rows} == {root.id, child.id}


def test_asset_scope_excludes_other_tenants(db, admin):
    other_tenant = Tenant(code="other", name="Other")
    db.add(other_tenant)
    db.flush()
    foreign = _asset(db, other_tenant.id, 1, "X")
    db.commit()
    scope = ScopeContext(tenant_id=admin.tenant_id, asset_ids=frozenset({foreign.id}))
    rows = apply_asset_scope(db.query(Asset), scope).all()
    assert rows == []


def test_asset_subtree_rejects_other_tenant_root(db, admin):
    other_tenant = Tenant(code="other-tree", name="Other")
    db.add(other_tenant)
    db.flush()
    foreign = _asset(db, other_tenant.id, 1, "FX")
    db.commit()
    assert resolve_asset_subtree(db, admin.tenant_id, foreign.id) == frozenset()


def test_apply_asset_scope_denies_device_only_context(db, admin):
    _asset(db, admin.tenant_id, 1, "A3")
    db.commit()
    scope = ScopeContext(tenant_id=admin.tenant_id, device_ids=frozenset({1}))
    assert apply_asset_scope(db.query(Asset), scope).all() == []


def test_apply_device_scope_excludes_other_tenants(db, admin):
    other_tenant = Tenant(code="other-device", name="Other")
    db.add(other_tenant)
    db.flush()
    mine = Device(
        tenant_id=admin.tenant_id,
        site_id=7,
        product_id=1,
        code="MINE",
        name="Mine",
    )
    foreign = Device(
        tenant_id=other_tenant.id,
        site_id=7,
        product_id=1,
        code="FOREIGN",
        name="Foreign",
    )
    db.add_all([mine, foreign])
    db.commit()
    scope = ScopeContext(tenant_id=admin.tenant_id, site_ids=frozenset({7}))
    rows = apply_device_scope(db.query(Device), scope).all()
    assert [row.id for row in rows] == [mine.id]
