"""成本核算领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class CostCalcService(BaseModuleService):
    MODULE = "cost_calc"
    ENTITY = "成本科目"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["科目名称", "费用类型", "金额", "发生日期", "经办人", "所属批次", "备注"]
    REQUIRED_FIELDS = ["科目名称", "费用类型", "金额"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交成本科目": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
