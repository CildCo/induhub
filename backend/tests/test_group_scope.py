import pytest

from induhub.core.errors import AppError
from induhub.core.scope import (
    apply_asset_scope,
    apply_device_scope,
    apply_site_scope,
    resolve_scope,
)
from induhub.modules.asset.models import AssetType
from induhub.modules.device.group_models import DeviceGroup, DeviceGroupMember
from induhub.modules.device.models import Device
from induhub.modules.iam.models import UserRole
from induhub.modules.iam.service import validate_scope
from induhub.modules.site.models import Asset, Site
from induhub.modules.tenant.models import Tenant


def _asset_type_id(db, tenant_id):
    asset_type = (
        db.query(AssetType).filter_by(tenant_id=tenant_id, code="group").first()
    )
    if asset_type is None:
        asset_type = AssetType(tenant_id=tenant_id, code="group", name="Group")
        db.add(asset_type)
        db.flush()
    return asset_type.id


def _site(db, tenant_id, code):
    site = Site(tenant_id=tenant_id, code=code, name=code)
    db.add(site)
    db.flush()
    return site


def _asset(db, tenant_id, site_id, code):
    asset = Asset(
        tenant_id=tenant_id,
        site_id=site_id,
        code=code,
        name=code,
        type_id=_asset_type_id(db, tenant_id),
    )
    db.add(asset)
    db.flush()
    return asset


def _device(db, tenant_id, code, site_id=None, asset_id=None):
    device = Device(
        tenant_id=tenant_id,
        site_id=site_id,
        product_id=1,
        asset_id=asset_id,
        code=code,
        name=code,
    )
    db.add(device)
    db.flush()
    return device


def _group(db, tenant_id, code):
    group = DeviceGroup(tenant_id=tenant_id, code=code, name=code)
    db.add(group)
    db.flush()
    return group


def _add_member(db, group, device):
    db.add(
        DeviceGroupMember(
            tenant_id=group.tenant_id,
            group_id=group.id,
            device_id=device.id,
        )
    )
    db.flush()


def _scope_to_group(db, user, group):
    relation = db.query(UserRole).filter_by(user_id=user.id).one()
    relation.scope_type = "device_group"
    relation.scope_id = group.id
    db.commit()


def test_group_scope_contains_only_member_devices(db, admin):
    group = _group(db, admin.tenant_id, "G1")
    member = _device(db, admin.tenant_id, "D1")
    outsider = _device(db, admin.tenant_id, "D2")
    _add_member(db, group, member)
    _scope_to_group(db, admin, group)

    scope = resolve_scope(db, admin)
    assert scope.group_ids == frozenset({group.id})
    assert scope.site_ids == frozenset()
    assert scope.asset_ids == frozenset()
    assert scope.device_ids == frozenset()

    rows = apply_device_scope(db.query(Device), scope).all()
    assert {row.id for row in rows} == {member.id}
    assert outsider.id not in {row.id for row in rows}


def test_group_scope_excludes_devices_in_other_groups(db, admin):
    group_a = _group(db, admin.tenant_id, "GA")
    group_b = _group(db, admin.tenant_id, "GB")
    device_a = _device(db, admin.tenant_id, "DA")
    device_b = _device(db, admin.tenant_id, "DB")
    _add_member(db, group_a, device_a)
    _add_member(db, group_b, device_b)
    _scope_to_group(db, admin, group_a)

    scope = resolve_scope(db, admin)
    assert scope.group_ids == frozenset({group_a.id})
    rows = apply_device_scope(db.query(Device), scope).all()
    assert {row.id for row in rows} == {device_a.id}
    assert device_b.id not in {row.id for row in rows}


def test_group_scope_derives_assets_and_sites(db, admin):
    site_in = _site(db, admin.tenant_id, "S1")
    site_out = _site(db, admin.tenant_id, "S2")
    asset_in = _asset(db, admin.tenant_id, site_in.id, "A1")
    asset_out = _asset(db, admin.tenant_id, site_out.id, "A2")
    group = _group(db, admin.tenant_id, "G1")
    member = _device(
        db, admin.tenant_id, "D1", site_id=site_in.id, asset_id=asset_in.id
    )
    _device(db, admin.tenant_id, "D2", site_id=site_out.id, asset_id=asset_out.id)
    _add_member(db, group, member)
    _scope_to_group(db, admin, group)

    scope = resolve_scope(db, admin)
    assert {row.id for row in apply_asset_scope(db.query(Asset), scope).all()} == {
        asset_in.id
    }
    assert {row.id for row in apply_site_scope(db.query(Site), scope).all()} == {
        site_in.id
    }


def test_group_scope_ignores_devices_without_asset_or_site(db, admin):
    group = _group(db, admin.tenant_id, "G1")
    member = _device(db, admin.tenant_id, "D1")
    _add_member(db, group, member)
    _scope_to_group(db, admin, group)

    scope = resolve_scope(db, admin)
    assert apply_asset_scope(db.query(Asset), scope).all() == []
    assert apply_site_scope(db.query(Site), scope).all() == []


def test_empty_group_denies_devices_assets_and_sites(db, admin):
    _site(db, admin.tenant_id, "S1")
    _asset(db, admin.tenant_id, 1, "A1")
    _device(db, admin.tenant_id, "D1", site_id=1, asset_id=1)
    group = _group(db, admin.tenant_id, "EMPTY")
    _scope_to_group(db, admin, group)

    scope = resolve_scope(db, admin)
    assert scope.group_ids == frozenset({group.id})
    assert apply_device_scope(db.query(Device), scope).all() == []
    assert apply_asset_scope(db.query(Asset), scope).all() == []
    assert apply_site_scope(db.query(Site), scope).all() == []


def test_group_scope_does_not_widen_to_tenant(db, admin):
    _asset_type_id(db, admin.tenant_id)
    site = _site(db, admin.tenant_id, "S1")
    asset = _asset(db, admin.tenant_id, site.id, "A1")
    group = _group(db, admin.tenant_id, "G1")
    member = _device(
        db, admin.tenant_id, "D1", site_id=site.id, asset_id=asset.id
    )
    _device(db, admin.tenant_id, "D2", site_id=site.id, asset_id=asset.id)
    _add_member(db, group, member)
    _scope_to_group(db, admin, group)

    tenant_scope_devices = db.query(Device).all()
    assert len(tenant_scope_devices) == 2

    scope = resolve_scope(db, admin)
    assert scope.site_ids is not None
    assert scope.asset_ids is not None
    assert scope.device_ids is not None
    assert {row.id for row in apply_device_scope(db.query(Device), scope).all()} == {
        member.id
    }


def test_tenant_scope_wins_over_group_scope(db, admin):
    group = _group(db, admin.tenant_id, "G1")
    relation = db.query(UserRole).filter_by(user_id=admin.id).one()
    relation.scope_type = "device_group"
    relation.scope_id = group.id
    db.flush()
    db.add(
        UserRole(
            tenant_id=admin.tenant_id,
            user_id=admin.id,
            role_id=relation.role_id,
            scope_type="tenant",
            scope_id=admin.tenant_id,
        )
    )
    db.commit()

    scope = resolve_scope(db, admin)
    assert scope.tenant_id == admin.tenant_id
    assert scope.group_ids is None
    assert scope.site_ids is None
    assert scope.asset_ids is None
    assert scope.device_ids is None


def test_validate_scope_accepts_group_of_own_tenant(db, admin):
    group = _group(db, admin.tenant_id, "G1")
    db.commit()
    assert (
        validate_scope(db, admin.tenant_id, "device_group", group.id) == group.id
    )


def test_validate_scope_rejects_cross_tenant_group(db, admin):
    other = Tenant(code="other", name="Other")
    db.add(other)
    db.flush()
    foreign_group = _group(db, other.id, "GX")
    db.commit()

    with pytest.raises(AppError) as excinfo:
        validate_scope(db, admin.tenant_id, "device_group", foreign_group.id)
    assert excinfo.value.status_code == 403


def test_validate_scope_rejects_unknown_group(db, admin):
    with pytest.raises(AppError) as excinfo:
        validate_scope(db, admin.tenant_id, "device_group", 999999)
    assert excinfo.value.status_code == 403
