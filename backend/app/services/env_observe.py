"""环境观测领域服务：气象数据校验和影响评估。"""
from __future__ import annotations

import re
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class EnvObserveService(BaseModuleService):
    MODULE = "env_observe"
    ENTITY = "环境数据"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["观测日期", "气温", "海风等级", "浪高", "降水量", "记录员", "对养殖影响"]
    REQUIRED_FIELDS = ["观测日期", "气温", "海风等级"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交环境数据": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def assess_impact(self, wind_level: str, wave_height: str, precipitation: str) -> tuple[str, bool]:
        """评估海况对养殖的影响程度。"""
        impact = "海况良好，正常作业"
        abnormal = False
        try:
            wind = int(re.search(r"\d+", str(wind_level)).group()) if re.search(r"\d+", str(wind_level)) else 0
        except (AttributeError, ValueError):
            wind = 0
        try:
            wave = float(re.search(r"[\d.]+", str(wave_height)).group()) if re.search(r"[\d.]+", str(wave_height)) else 0
        except (AttributeError, ValueError):
            wave = 0
        try:
            rain = float(re.search(r"[\d.]+", str(precipitation)).group()) if re.search(r"[\d.]+", str(precipitation)) else 0
        except (AttributeError, ValueError):
            rain = 0

        if wind >= 7 or wave >= 2.0:
            impact = "大风浪，暂停出海作业"
            abnormal = True
        elif wind >= 5 or wave >= 1.5:
            impact = "海况一般，注意安全作业"
        if rain >= 50:
            impact = "暴雨天气，注意防洪排涝"
            abnormal = True
        elif rain >= 25:
            impact = "中雨天气，减少投喂量"
        return impact, abnormal

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        # 自动评估影响
        impact, abnormal = self.assess_impact(
            str(values.get("海风等级", "")),
            str(values.get("浪高", "")),
            str(values.get("降水量", "")),
        )
        if not values.get("对养殖影响"):
            values["对养殖影响"] = impact
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = abnormal
        rows.append(entry)
        return entry, []