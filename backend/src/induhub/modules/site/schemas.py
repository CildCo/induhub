from pydantic import BaseModel, ConfigDict

from induhub.modules.asset.schemas import AssetTypeCode


class SiteIn(BaseModel):
    code: str
    name: str
    timezone: str = "Asia/Shanghai"


class SiteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    timezone: str


class AssetIn(BaseModel):
    site_id: int
    parent_id: int | None = None
    code: str
    name: str
    type_id: int | None = None
    # Legacy P0 input; resolved to ``type_id`` by the asset service. Bounded
    # like an asset type code so an overlong value cannot overflow the column.
    type: AssetTypeCode = "group"


class AssetUpdate(BaseModel):
    parent_id: int | None = None
    name: str | None = None
    type_id: int | None = None
    # Legacy P0 input; resolved to ``type_id`` by the asset service.
    type: AssetTypeCode | None = None


class AssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    site_id: int
    parent_id: int | None
    code: str
    name: str
    type_id: int
