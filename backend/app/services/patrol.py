"""巡塘记录领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class PatrolService(BaseModuleService):
    MODULE = "patrol"
    ENTITY = "巡塘日志"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["巡塘日期", "巡塘区域", "异常现象", "处理措施", "巡塘员", "水温", "备注"]
    REQUIRED_FIELDS = ["巡塘日期", "巡塘区域", "异常现象"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交巡塘日志": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
