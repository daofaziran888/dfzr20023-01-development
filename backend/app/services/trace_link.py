"""溯源链领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class TraceLinkService(BaseModuleService):
    MODULE = "trace_link"
    ENTITY = "溯源码"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["产品批次", "溯源码", "养殖区", "饲料批次", "加工日期", "质检结果", "扫码数"]
    REQUIRED_FIELDS = ["产品批次", "溯源码", "养殖区"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交溯源码": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
