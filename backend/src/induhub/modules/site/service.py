from sqlalchemy.orm import Session

from induhub.core.errors import AppError
from induhub.modules.site.models import Asset


def build_tree(
    assets: list[Asset], device_counts: dict[int, int] | None = None
) -> list[dict]:
    counts = device_counts or {}
    nodes = {
        asset.id: {
            "id": asset.id,
            "site_id": asset.site_id,
            "parent_id": asset.parent_id,
            "code": asset.code,
            "name": asset.name,
            "type_id": asset.type_id,
            "device_count": counts.get(asset.id, 0),
            "children": [],
        }
        for asset in assets
    }
    roots: list[dict] = []
    for node in nodes.values():
        parent = nodes.get(node["parent_id"])
        if parent is None:
            roots.append(node)
        else:
            parent["children"].append(node)
    return roots


def ensure_no_cycle(db: Session, asset: Asset, new_parent_id: int | None) -> None:
    cursor = new_parent_id
    while cursor is not None:
        if cursor == asset.id:
            raise AppError("CONFLICT_ASSET_CYCLE", "资产层级不能成环", status_code=409)
        parent = db.get(Asset, cursor)
        cursor = parent.parent_id if parent else None
