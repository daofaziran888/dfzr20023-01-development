"""饲料采购领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class FeedPurchaseService(BaseModuleService):
    MODULE = "feed_purchase"
    ENTITY = "采购记录"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["采购日期", "供应商", "饲料类型", "数量", "单价", "质检报告", "经办人"]
    REQUIRED_FIELDS = ["采购日期", "供应商", "饲料类型"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交采购记录": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
