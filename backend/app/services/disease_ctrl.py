"""疫病防治领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class DiseaseCtrlService(BaseModuleService):
    MODULE = "disease_ctrl"
    ENTITY = "防治记录"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["养殖区", "病症描述", "用药名称", "用量", "施药日期", "兽医", "恢复评估"]
    REQUIRED_FIELDS = ["养殖区", "病症描述", "用药名称"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交防治记录": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
