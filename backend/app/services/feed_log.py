"""投喂记录领域服务：关联养殖区和饲料采购，校验投喂量合理性。"""
from __future__ import annotations

import re
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class FeedLogService(BaseModuleService):
    MODULE = "feed_log"
    ENTITY = "投喂批次"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["饲料类型", "投喂量", "投喂时间", "投喂区域", "操作员", "风向风力", "备注"]
    REQUIRED_FIELDS = ["饲料类型", "投喂量", "投喂时间"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交投喂批次": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def get_feed_availability(self, feed_type: str) -> dict[str, Any]:
        """查询饲料采购库存是否匹配投喂需求。"""
        purchases = store.rows("feed_purchase")
        matching = [r for r in purchases
                   if feed_type and feed_type.casefold() in str(r.get("饲料类型", "")).casefold()]
        total_purchased = sum(
            int(re.search(r"\d+", str(r.get("数量", "0"))).group())
            for r in matching
            if re.search(r"\d+", str(r.get("数量", "0")))
        )
        feed_logs = store.rows("feed_log")
        total_fed = sum(
            int(re.search(r"\d+", str(r.get("投喂量", "0"))).group())
            for r in feed_logs
            if feed_type and feed_type.casefold() in str(r.get("饲料类型", "")).casefold()
            and re.search(r"\d+", str(r.get("投喂量", "0")))
        )
        return {
            "feed_type": feed_type,
            "total_purchased_kg": total_purchased,
            "total_fed_kg": total_fed,
            "remaining_kg": max(0, total_purchased - total_fed),
        }

    def get_zone_feed_history(self, zone: str) -> list[dict[str, Any]]:
        """查询指定养殖区的投喂历史。"""
        all_logs = store.rows("feed_log")
        return [
            row for row in all_logs
            if str(row.get("投喂区域", "")) == zone
        ]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        errors = []
        amount = str(values.get("投喂量", ""))
        if amount:
            amt = re.search(r"[\d.]+", amount)
            if amt and float(amt.group()) <= 0:
                errors.append("投喂量必须大于0")
            if amt and float(amt.group()) > 5000:
                errors.append("单次投喂量不宜超过5000kg")
        feed_zone = str(values.get("投喂区域", ""))
        if feed_zone:
            aquafarms = store.rows("aquafarm")
            if not any(feed_zone == str(r.get("海域编号", "")) or feed_zone == str(r.get("id", ""))
                      for r in aquafarms):
                errors.append(f"投喂区域 {feed_zone} 未在养殖区登记中找到")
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
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []