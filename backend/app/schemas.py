"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    model_config = {"extra": "allow"}

    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    model_config = {"extra": "allow"}

    action: str
    remark: str | None = None
    # 复杂业务动作（回执编号、取样状态、现场读数等）的结构化参数，
    # 通用动作路由把它透传给领域服务；老模块忽略即可。
    data: dict[str, Any] = Field(default_factory=dict)
