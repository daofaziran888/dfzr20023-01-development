"""证照管理领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class CertificateService(BaseModuleService):
    MODULE = "certificate"
    ENTITY = "资质证照"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["证照名称", "发证机关", "有效期", "证照编号", "持有人", "年检日期", "备注"]
    REQUIRED_FIELDS = ["证照名称", "发证机关", "有效期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交资质证照": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
