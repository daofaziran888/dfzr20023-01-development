"""亲本管理领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ParentFishService(BaseModuleService):
    MODULE = "parent_fish"
    ENTITY = "亲本档案"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["亲本编号", "品种", "来源", "体重", "体长", "产卵记录", "培育员"]
    REQUIRED_FIELDS = ["亲本编号", "品种", "来源"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交亲本档案": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
