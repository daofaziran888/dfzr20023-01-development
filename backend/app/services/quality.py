"""质量检测领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class QualityService(BaseModuleService):
    MODULE = "quality"
    ENTITY = "质检报告"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["检测日期", "检测批次", "检测项目", "检测结果", "检测标准", "检测机构", "判级"]
    REQUIRED_FIELDS = ["检测日期", "检测批次", "检测项目"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交质检报告": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
