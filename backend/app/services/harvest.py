"""收获批次领域服务：从鱼苗投放预估出塘规格，跨模块计算。"""
from __future__ import annotations

import re
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class HarvestService(BaseModuleService):
    MODULE = "harvest"
    ENTITY = "收获批次"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["收获日期", "养殖区", "出塘规格", "总重量", "收购商", "质量等级", "操作员"]
    REQUIRED_FIELDS = ["收获日期", "养殖区", "出塘规格"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交收获批次": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def predict_specification(self, aquafarm_zone: str) -> dict[str, Any] | None:
        """基于对应养殖区的鱼苗投放数据，预估出塘规格。"""
        if not aquafarm_zone:
            return None
        aquafarm = store.find("aquafarm", 0)
        all_farms = store.rows("aquafarm")
        target_zone = next(
            (row for row in all_farms
             if str(row.get("海域编号", "")) == aquafarm_zone or
             str(row.get("id", "")) == str(aquafarm_zone)),
            None
        )
        if not target_zone:
            return None
        # 查找所有鱼苗投放记录
        fry_rows = store.rows("fry_batch")
        related_fry = [
            row for row in fry_rows
            if str(row.get("鱼苗品种", "")) == str(target_zone.get("养殖品种", ""))
        ]
        if not related_fry:
            return None
        # 取最新投放批次的存活预估
        latest = max(related_fry, key=lambda r: str(r.get("投放日期", "")))
        survival_str = str(latest.get("存活预估", "85%"))
        survival_rate = 0.85
        rate_match = re.search(r"(\d+)", survival_str)
        if rate_match:
            survival_rate = int(rate_match.group(1)) / 100
        density_str = str(target_zone.get("投放密度", ""))
        density_match = re.search(r"(\d+)", density_str)
        initial_density = int(density_match.group(1)) if density_match else 10
        effective_density = initial_density * survival_rate
        estimated_spec = f"约{int(effective_density * 40)}g/尾"
        return {
            "aquafarm": target_zone.get("海域编号"),
            "breed": target_zone.get("养殖品种"),
            "fry_batch": latest.get("检疫编号"),
            "survival_rate": f"{int(survival_rate * 100)}%",
            "estimated_spec": estimated_spec,
            "effective_density": f"{effective_density:.1f}尾/m³",
        }

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        errors = []
        total_weight = str(values.get("总重量", ""))
        if total_weight:
            wt = re.search(r"[\d.]+", total_weight)
            if wt and float(wt.group()) <= 0:
                errors.append("总重量必须大于0")
        spec = str(values.get("出塘规格", ""))
        if spec and not re.search(r"\d+", spec):
            errors.append("出塘规格需包含数值")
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
        # 存入预测关联信息
        pred = self.predict_specification(values.get("养殖区", "") or str(entry["id"]))
        if pred:
            entry["_prediction"] = pred
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []