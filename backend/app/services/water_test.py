"""水质检测领域服务：pH/溶解氧业务校验、超标自动标记。"""
from __future__ import annotations

import re
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class WaterTestService(BaseModuleService):
    MODULE = "water_test"
    ENTITY = "水质记录"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["监测点位", "pH值", "溶解氧", "氨氮浓度", "水温", "采样日期", "检测员"]
    REQUIRED_FIELDS = ["监测点位", "pH值", "溶解氧"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交水质记录": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    WATER_QUALITY_THRESHOLDS = {
        "pH低": 6.5, "pH高": 9.0,
        "溶解氧低": 5.0,
        "氨氮高": 0.50,
    }

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        errors = []
        # pH值校验：必须在0-14范围内
        ph_val = values.get("pH值", "")
        if ph_val:
            try:
                ph_num = float(re.search(r"[\d.]+", str(ph_val)).group())
                if ph_num < 0 or ph_num > 14:
                    errors.append("pH值必须在0-14之间")
            except (ValueError, AttributeError):
                errors.append("pH值需为有效数值")
        # 溶解氧必须是正值
        do_val = values.get("溶解氧", "")
        if do_val:
            do_num = re.search(r"[\d.]+", str(do_val))
            if do_num and float(do_num.group()) <= 0:
                errors.append("溶解氧必须大于0")
        # 水温合理范围
        temp_val = values.get("水温", "")
        if temp_val:
            temp_num = re.search(r"[\d.]+", str(temp_val))
            if temp_num:
                t = float(temp_num.group())
                if t < -5 or t > 40:
                    errors.append("水温应在-5℃至40℃之间")
        if errors:
            return None, errors
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        # 自动超标标记
        entry["abnormal"] = self._check_abnormal(values)
        rows.append(entry)
        return entry, []

    @staticmethod
    def _check_abnormal(values: dict[str, Any]) -> bool:
        """基于阈值自动判断水质是否异常。"""
        checks = []
        ph_val = values.get("pH值", "")
        if ph_val:
            try:
                ph_num = float(re.search(r"[\d.]+", str(ph_val)).group())
                if ph_num < 6.5 or ph_num > 9.0:
                    checks.append(True)
            except (ValueError, AttributeError):
                pass
        do_val = values.get("溶解氧", "")
        if do_val:
            try:
                do_num = float(re.search(r"[\d.]+", str(do_val)).group())
                if do_num < 5.0:
                    checks.append(True)
            except (ValueError, AttributeError):
                pass
        nh3_val = values.get("氨氮浓度", "")
        if nh3_val:
            try:
                nh3_num = float(re.search(r"[\d.]+", str(nh3_val)).group())
                if nh3_num > 0.50:
                    checks.append(True)
            except (ValueError, AttributeError):
                pass
        return any(checks)