"""环境评估领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class EnvAssessService(BaseModuleService):
    MODULE = "env_assess"
    ENTITY = "评估报告"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["评估日期", "评估区域", "评估指标", "评估结论", "评估机构", "整改要求", "负责人"]
    REQUIRED_FIELDS = ["评估日期", "评估区域", "评估指标"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交评估报告": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
