"""船只调度领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ShipScheduleService(BaseModuleService):
    MODULE = "ship_schedule"
    ENTITY = "作业船只"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["船名", "船号", "作业类型", "船长", "出航时间", "返航时间", "燃料消耗"]
    REQUIRED_FIELDS = ["船名", "船号", "作业类型"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交作业船只": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
