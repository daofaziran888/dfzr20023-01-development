"""养殖区登记领域服务：业务校验、跨模块联动。"""
from __future__ import annotations

import re
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class AquafarmService(BaseModuleService):
    MODULE = "aquafarm"
    ENTITY = "养殖区"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["海域编号", "养殖品种", "投放密度", "面积", "负责人", "建区日期", "备注"]
    REQUIRED_FIELDS = ["海域编号", "养殖品种", "投放密度"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交养殖区": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        errors = []
        # 海域编号格式校验
        zone_no = str(values.get("海域编号", ""))
        if not re.match(r"^AQUA-\d{3}$", zone_no):
            errors.append("海域编号需为AQUA-XXX格式（三位数字）")
        # 面积必须为正数格式
        area = str(values.get("面积", ""))
        if area:
            area_num = re.search(r"[\d.]+", area)
            if area_num and float(area_num.group()) <= 0:
                errors.append("面积必须大于0")
        # 投放密度校验
        density = str(values.get("投放密度", ""))
        if density and not re.search(r"\d+", density):
            errors.append("投放密度需包含数值")
        if errors:
            return None, errors
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        # 检查海域编号唯一
        if any(row.get("海域编号") == values.get("海域编号") for row in rows):
            return None, [f"海域编号 {values.get('海域编号')} 已存在"]
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []