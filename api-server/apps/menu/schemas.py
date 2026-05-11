"""menu app 请求/响应 Pydantic 模型"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CalcGoodsFeature(BaseModel):
    id: int | None = None
    nature: str | None = None


class CalcGoodsMaterial(BaseModel):
    id: int | None = None
    material_id: int | None = None
    material_name: str | None = None
    num: int = 1


class CalcGoods(BaseModel):
    id: int | None = None
    goods_id: int | None = None
    goods_name: str | None = None
    price_id: int | None = None
    num: int = 1
    features: list[CalcGoodsFeature] = Field(default_factory=list)
    goods_materials: list[CalcGoodsMaterial] = Field(default_factory=list)


class CalcPackageGoods(BaseModel):
    id: int | None = None
    goods_id: int | None = None
    price_id: int | None = None
    num: int | None = 1
    goods_name: str | None = None
    features: list[CalcGoodsFeature] = Field(default_factory=list)


class CalcPackage(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: int | None = None
    goods_name: str | None = None
    num: int = 1
    goods: list[CalcPackageGoods] = Field(default_factory=list)


class CalcRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    site_id: str
    client_id: str | None = None
    area_id: str | None = None
    user_card_md5: str | None = None
    shift_id: str | None = None
    user_level: str | None = None
    level_id: Any = None
    from_type: int | None = None
    order_type: int | None = None
    sale_address: int | None = None
    goods: list[CalcGoods] = Field(default_factory=list)
    packages: list[CalcPackage] = Field(default_factory=list)
    user_id: int | None = None
    user_name: str | None = None
    operator_name: str | None = None
