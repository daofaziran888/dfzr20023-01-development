"""设备维护领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class EquipMaintService(BaseModuleService):
    MODULE = "equip_maint"
    ENTITY = "养殖设备"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["设备名称", "安装位置", "型号", "上次维护", "下次维护", "维护人员", "状态"]
    REQUIRED_FIELDS = ["设备名称", "安装位置", "型号"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交养殖设备": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
