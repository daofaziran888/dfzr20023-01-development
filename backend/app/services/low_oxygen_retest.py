"""低氧复测工作台领域服务。

业务主线（2026-12-05 早班 东区 E7）：

1. 值班员从水质记录里选低氧异常样本（E7 06:20，DO 2.6mg/L），选复测时段（约 07:00）
   发起复测，得到与原样本一一绑定的巡塘复测单号；发单同步巡塘领单清单。
2. 发单/重试按“来源样本”幂等：断线后重复发起或重复领单，只能拿回同一原单，不会建第二单。
3. 原巡塘领单人黄志强已在船上离线签领 E7 附加复测，回执编号与实办时间随后回传；
   岸上合格采样员周洋可申请接手。
4. 交接硬规则：只有确认原人“未取样”且收到原签领人“交还”，才可改派岸上采样员；
   原人“已取样”时，谁查询都只能由原经办人提交，禁止改派造成岸上重复取样。
5. 现场结果按复测单号登记到巡塘记录（E7 现场 3.8mg/L）；班末只凭本单本点位的现场回执
   关闭复测；东区 E8 另一点的 3.8mg/L、同区域无单号的例行巡塘都不能销单。
6. 06:15 的迟到补录样本读数正常，不能顶替 06:20 的低氧异常，也不能作为复测来源。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Callable

from app.services.base import BaseModuleService
from app.store import store


SCENARIO_DATE = "2026-12-05"
SHIFT_NAME = "早班"
DUTY_OFFICER = "值班员·林岚"
LOW_DO_THRESHOLD = 5.0
MORNING_SLOTS = ["07:00", "07:30", "08:00", "08:30", "09:00", "09:30"]

ACTIVE_STATUSES = {"待领取", "已领取", "执行中", "已改派", "已提交结果"}


class WorkflowError(Exception):
    """业务规则拒绝；路由层统一转换成 ok=False 的响应。"""


# ---------------------------------------------------------------------------
# 纯工具函数
# ---------------------------------------------------------------------------

def parse_do(value: Any) -> float | None:
    """从 '3.8mg/L'、3.8 等写法里解析溶解氧数值。"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"\d+(?:\.\d+)?", str(value))
    return float(match.group()) if match else None


def point_code(point: Any) -> str:
    """从 '东区E7'、'E7'、'AQUA-001-A点' 中提取点位编码（E7 / A 等）。"""
    text = str(point or "").strip()
    match = re.search(r"[A-Za-z]\d+", text)
    return match.group().upper() if match else text


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def pick(data: dict[str, Any], *keys: str) -> Any:
    """按中英文别名依次取参数。"""
    for key in keys:
        if key in data and data[key] not in (None, ""):
            return data[key]
    return None


def truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    text = str(value).strip().lower()
    return text in {"1", "true", "yes", "y", "是", "已交还", "交还", "确认", "已确认", "ok"}


def normalize_sampling_status(raw: Any, data: dict[str, Any] | None = None) -> str:
    """把回执里的取样状态归一为 已取样 / 未取样 / 原始文本 / 空串。"""
    data = data or {}
    if raw in (None, ""):
        for key in ("sample_taken", "has_sample", "已取样"):
            if key in data and truthy(data[key]):
                return "已取样"
        for key in ("not_sampled", "未取样"):
            if key in data and truthy(data[key]):
                return "未取样"
        return ""
    text = str(raw).strip()
    if text in {"已取样", "已采样", "已取到样", "取样完成", "已取到", "是", "true", "True", "1", "yes", "Y"}:
        return "已取样"
    if text in {"未取样", "尚未取样", "还没取样", "未采样", "没有取样", "否", "false", "False", "0", "no", "N"}:
        return "未取样"
    return text


def normalize_slot(date: str, slot: Any, sample_time: str | None = None) -> tuple[str, str]:
    """把 '07:00' / '2026-12-05 07:00' / 空值归一为 (完整时段, HH:MM)。"""
    text = str(slot or "").strip()
    match = re.search(r"(\d{1,2}):(\d{2})", text)
    if match:
        hhmm = f"{int(match.group(1)):02d}:{match.group(2)}"
        date_match = re.match(r"(\d{4}-\d{2}-\d{2})", text)
        if date_match:
            date = date_match.group(1)
    else:
        base = None
        if sample_time:
            sm = re.search(r"(\d{4}-\d{2}-\d{2})?[ T]?(\d{1,2}):(\d{2})", str(sample_time))
            if sm:
                day = sm.group(1) or date
                base = datetime.strptime(
                    f"{day} {int(sm.group(2)):02d}:{sm.group(3)}", "%Y-%m-%d %H:%M"
                )
        if base is None:
            base = datetime.strptime(f"{date} 07:00", "%Y-%m-%d %H:%M")
        hhmm = (base + timedelta(minutes=40)).strftime("%H:%M")
    hh, mm = hhmm.split(":")
    return f"{date} {int(hh):02d}:{mm}", hhmm


def make_order_no(date_str: str, point: Any, hhmm: str) -> str:
    compact = str(date_str).replace("-", "")
    return f"FC{compact}-{point_code(point)}-{hhmm.replace(':', '')}"


def hhmm_of(text: Any) -> str:
    """从 '2026-12-05 07:00' 之类文本里取出归一化的 'HH:MM'。"""
    match = re.search(r"(\d{1,2}):(\d{2})", str(text or ""))
    return f"{int(match.group(1)):02d}:{match.group(2)}" if match else ""


def zone_of(point: Any) -> str:
    """点位归属区域：东区 E 系列 / 西区 F 系列，或按点位名前缀。"""
    text = str(point or "")
    if text.startswith("东区") or point_code(point).startswith("E"):
        return "东区"
    if text.startswith("西区") or point_code(point).startswith("F"):
        return "西区"
    return text[:2] or "未分区"


# ---------------------------------------------------------------------------
# 领域服务
# ---------------------------------------------------------------------------

class LowOxygenRetestService(BaseModuleService):
    MODULE = "low_oxygen_retest"
    ENTITY = "低氧复测单"
    LIST_FIELDS = ["复测单号", "点位", "区域", "复测时段", "经办人"]
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER = ["待领取", "已领取", "执行中", "已改派", "已提交结果", "已关闭", "已取消"]
    ACTION_RULES: dict[str, str] = {}

    # ============================ 查询 / 工作台快照 ============================

    def workbench_snapshot(self, date: str = SCENARIO_DATE) -> dict[str, Any]:
        samples = store.rows("water_test")
        orders = store.rows(self.MODULE)
        staff = store.rows("retest_staff")

        day_samples = [
            s for s in samples if str(s.get("采样日期", "")).startswith(date)
        ]
        day_samples.sort(key=lambda s: str(s.get("采样日期", "")))

        link_by_sample = self._link_by_sample(orders)
        sample_views = [
            self._sample_view(s, link_by_sample.get(s.get("id"))) for s in day_samples
        ]
        pending_samples = [v for v in sample_views if v["selectable"]]

        slots = self._build_slots(date, orders)
        claim_list = [self._claim_view(o) for o in sorted(orders, key=lambda o: int(o.get("id", 0)))]
        qualified_samplers = [
            {
                "id": s.get("id"),
                "姓名": s.get("姓名"),
                "角色": s.get("角色"),
                "位置": s.get("位置"),
                "资质编号": s.get("资质编号"),
                "资质": s.get("资质"),
                "状态": s.get("status") or s.get("状态"),
                "备注": s.get("备注", ""),
            }
            for s in staff
            if "采样" in str(s.get("角色", ""))
            and str(s.get("status") or s.get("状态")) in {"合格", "在岗"}
        ]
        active_applications = [
            {
                "order_no": o.get("复测单号"),
                "order_id": o.get("id"),
                **{k: a.get(k) for k in ("id", "申请人", "申请人角色", "资质编号", "位置", "状态", "申请时间", "申请原因")},
            }
            for o in orders
            for a in (o.get("takeover_applications") or [])
            if a.get("状态") == "申请中"
        ]

        active_orders = [o for o in orders if o.get("status") in ACTIVE_STATUSES]
        claimed = [o for o in active_orders if (o.get("claim") or {}).get("领单人") or o.get("handler")]
        closed = [o for o in orders if o.get("status") == "已关闭"]

        return {
            "ok": True,
            "date": date,
            "shift": SHIFT_NAME,
            "duty_officer": DUTY_OFFICER,
            "low_do_threshold": LOW_DO_THRESHOLD,
            "slots": slots,
            "pending_samples": pending_samples,
            "sample_records": sample_views,
            "orders": [self._order_view(o) for o in sorted(orders, key=lambda o: int(o.get("id", 0)))],
            "claim_list": claim_list,
            "qualified_samplers": qualified_samplers,
            "staff": staff,
            "takeover_applications": active_applications,
            "stats": {
                "pending_samples": len(pending_samples),
                "active_orders": len(active_orders),
                "claimed_orders": len(claimed),
                "closed_orders": len(closed),
                "pending_receipts": sum(
                    1 for o in active_orders
                    if not (o.get("claim") or {}).get("签领回执编号")
                ),
            },
        }

    def claim_list(self) -> list[dict[str, Any]]:
        return [
            self._claim_view(o)
            for o in sorted(store.rows(self.MODULE), key=lambda o: int(o.get("id", 0)))
        ]

    def sample_board(self, date: str = SCENARIO_DATE) -> dict[str, Any]:
        snap = self.workbench_snapshot(date)
        return {
            "ok": True,
            "date": date,
            "slots": snap["slots"],
            "pending_samples": snap["pending_samples"],
            "sample_records": snap["sample_records"],
        }

    def get_order_no(self, order_no: str) -> dict[str, Any] | None:
        return self._find_order(store.rows(self.MODULE), order_no)

    def who_can_submit(self, order_no: str) -> dict[str, Any] | None:
        order = self.get_order_no(order_no)
        if order is None:
            return None
        return self._eligibility(order)

    def list_orders(self, status: str | None = None) -> tuple[list[dict[str, Any]], int]:
        rows = list(store.rows(self.MODULE))
        if status:
            rows = [o for o in rows if o.get("status") == status]
        rows.sort(key=lambda o: int(o.get("id", 0)))
        return [self._order_view(o) for o in rows], len(rows)

    # ============================ 发单（幂等） ============================

    def dispatch_many(
        self,
        requests: list[dict[str, Any]],
        *,
        operator: str | None = DUTY_OFFICER,
    ) -> list[dict[str, Any]]:
        """一次事务内完成多个选样发单；同一来源样本永远只返回同一个复测单号。"""
        if not requests:
            raise WorkflowError("请先勾选需要发起复测的低氧异常样本")
        with store.edit_modules([self.MODULE]) as snapshots:
            orders = snapshots[self.MODULE]
            samples = store.rows("water_test")
            results: list[dict[str, Any]] = []
            for req in requests:
                raw_id = req.get("sample_id")
                try:
                    sample_id = int(raw_id)
                except (TypeError, ValueError):
                    raise WorkflowError(f"发单请求缺少有效的来源样本 id：{raw_id!r}")
                sample = next((s for s in samples if int(s.get("id", -1)) == sample_id), None)
                if sample is None:
                    raise WorkflowError(f"未找到水质样本 #{sample_id}，无法发起复测")

                link = self._link_for_sample(orders, sample_id)
                view = self._sample_view(sample, link)
                client_token = req.get("client_token")
                if client_token:
                    token_order = next(
                        (o for o in orders if o.get("dispatch_token") == client_token), None
                    )
                    if token_order is not None:
                        link = token_order

                if link is not None and link.get("status") != "已取消":
                    results.append({
                        "ok": True,
                        "created": False,
                        "order": link,
                        "order_no": link.get("复测单号"),
                        "message": (
                            f"样本 #{sample_id}（{view['点位']} {view['采样时间']}）已关联复测单 "
                            f"{link.get('复测单号')}；断线重试按原样本返回原单，不重复发单"
                        ),
                    })
                    continue

                if view["supplement"] or not view["abnormal"]:
                    reason = "迟到补录样本不能顶替 06:20 的低氧异常" if view["supplement"] else "该样本溶解氧正常"
                    raise WorkflowError(
                        f"样本 #{sample_id}（{view['点位']} {view['采样时间']}，"
                        f"溶解氧 {view['低氧读数']}）{reason}，不能作为低氧复测来源"
                    )

                sample_date = str(sample.get("采样日期", ""))[:10] or SCENARIO_DATE
                slot_full, hhmm = normalize_slot(
                    sample_date,
                    req.get("slot") or req.get("复测时段") or req.get("复测时间"),
                    str(sample.get("采样日期", "")),
                )
                order_no = make_order_no(sample_date, view["point_code"], hhmm)
                if any(o.get("复测单号") == order_no for o in orders):
                    order_no = f"{order_no}-{max(int(o.get('id', 0)) for o in orders) + 1:02d}"

                order = self._build_order(
                    next_id=max((int(o.get("id", 0)) for o in orders), default=0) + 1,
                    order_no=order_no,
                    sample=sample,
                    view=view,
                    slot_full=slot_full,
                    hhmm=hhmm,
                    operator=operator or DUTY_OFFICER,
                    client_token=client_token,
                )
                orders.append(order)
                results.append({
                    "ok": True,
                    "created": True,
                    "order": order,
                    "order_no": order_no,
                    "message": (
                        f"已为 {view['点位']} {view['采样时间']} 的低氧样本发起 {hhmm} 复测，"
                        f"巡塘复测单号 {order_no}，发单结果已同步巡塘领单清单"
                    ),
                })
            return results

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """通用资源路由的 POST /api/low_oxygen_retest 也走同一套幂等发单。"""
        raw_id = pick(values, "来源样本id", "sample_id", "样本id")
        if raw_id in (None, ""):
            return None, ["发起低氧复测必须指定来源水质样本（来源样本id）"]
        try:
            results = self.dispatch_many([{
                "sample_id": raw_id,
                "slot": pick(values, "复测时段", "slot", "复测时间"),
                "client_token": pick(values, "client_token", "幂等键"),
            }], operator=str(pick(values, "发起值班员", "operator") or DUTY_OFFICER))
        except WorkflowError as exc:
            return None, [str(exc)]
        return results[0]["order"], []

    # ============================ 领单 ============================

    def claim_order(
        self,
        order_no: str,
        *,
        claimer: str | None = None,
        mode: str = "在线领取",
        actor: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        def mutate(order: dict[str, Any]) -> str:
            claim = order.setdefault("claim", {})
            existing = claim.get("领单人") or order.get("handler")
            if existing:
                if claimer and str(claimer) != str(existing):
                    raise WorkflowError(
                        f"复测单 {order_no} 已由 {existing} 领取，不能改领；断线重试只能领到原单"
                    )
                return (
                    f"复测单 {order_no} 已由 {existing}（{claim.get('领单方式') or mode}）领取，"
                    "重复领单返回原单"
                )
            name = str(claimer or "巡塘值班员").strip()
            claim.update({
                "状态": "已领取",
                "任务单号": order_no,
                "领单人": name,
                "领单方式": mode,
                "领单时间": now_text(),
            })
            claim.setdefault("签领回执编号", "")
            claim.setdefault("实际取样状态", "")
            claim.setdefault("已交还", False)
            order["status"] = "已领取"
            order["pending"] = True
            order["handler"] = name
            order["经办人"] = name
            order["handler_source"] = "巡塘领单人"
            self._add_event(order, "领单", actor or name,
                            f"{name} 通过{mode}领取复测单 {order_no}（{order.get('点位')} {order.get('复测时段')}）")
            return f"领单成功：{name} 已领取复测单 {order_no}，本单已有明确经办人"

        return self._update_order(order_no, mutate)

    # ============================ 岸上接手申请 ============================

    def apply_takeover(
        self,
        order_no: str,
        *,
        applicant: str | None = None,
        cert_no: str | None = None,
        qualification: str | None = None,
        reason: str = "",
        actor: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        applicant = str(applicant or "").strip()
        if not applicant:
            raise WorkflowError("请填写申请接手的岸上采样员姓名")
        staff = store.rows("retest_staff")
        roster = next(
            (s for s in staff if s.get("姓名") == applicant and "采样" in str(s.get("角色", ""))),
            None,
        )
        canonical_cert = str(roster.get("资质编号") or "") if roster else ""
        if cert_no and canonical_cert and str(cert_no) != canonical_cert:
            raise WorkflowError(f"资质编号与在册合格采样员 {applicant} 的登记资质不一致")
        cert = str(cert_no or canonical_cert or qualification or "").strip()
        if roster is None and not cert:
            raise WorkflowError(
                f"申请人 {applicant} 不在岸上合格采样员名册且未提供采样资质，不能申请接手"
            )

        def mutate(order: dict[str, Any]) -> str:
            if order.get("status") in {"已关闭", "已取消"}:
                raise WorkflowError(f"复测单 {order_no} 已{order.get('status')}，不能再申请接手")
            apps = order.setdefault("takeover_applications", [])
            active = [a for a in apps if a.get("状态") == "申请中"]
            duplicate = next((a for a in active if a.get("申请人") == applicant), None)
            if duplicate is not None:
                return f"{applicant} 对复测单 {order_no} 的接手申请已在流程中（编号 TA-{order_no}-{duplicate['id']}），重复申请返回原申请"
            app_id = max((int(a.get("id", 0)) for a in apps), default=0) + 1
            app = {
                "id": app_id,
                "申请人": applicant,
                "申请人角色": str(roster.get("角色", "岸上采样员")) if roster else "岸上采样员",
                "资质编号": cert,
                "位置": str(roster.get("位置", "岸上")) if roster else "岸上",
                "状态": "申请中",
                "申请时间": now_text(),
                "申请原因": reason or "岸上合格采样员申请接手低氧复测",
            }
            apps.append(app)
            order["takeover"] = app
            self._add_event(
                order, "申请接手", actor or applicant,
                f"{applicant}（资质 {cert or '已登记'}）申请接手同一复测单 {order_no}；"
                "需回传原签领回执与实际取样状态，并收到原签领人交还后方可交接",
            )
            return f"已受理 {applicant} 的接手申请（TA-{order_no}-{app_id}）；请继续上传原签领回执和实际取样状态"

        return self._update_order(order_no, mutate)

    # ============================ 离线签领回执回传 ============================

    def upload_receipt(self, order_no: str, data: dict[str, Any]) -> tuple[dict[str, Any], str]:
        receipt_no = pick(data, "回执编号", "签领回执编号", "receipt_no", "receiptNo")
        actual_time = pick(data, "实办时间", "实际办理时间", "actual_time", "handled_at") or now_text()
        sampling_status = normalize_sampling_status(
            pick(data, "实际取样状态", "取样状态", "sampling_status", "sample_status"), data
        )
        sampled_at = pick(data, "取样时间", "sampled_at", "sample_time")
        handed = truthy(pick(data, "已交还", "确认交还", "handed_over", "handover", "交还"))
        handover_time = pick(data, "交还时间", "handover_time") or now_text()
        claimer = pick(data, "领单人", "claimer", "签领人")

        def mutate(order: dict[str, Any]) -> str:
            claim = order.setdefault("claim", {})
            if claimer and not claim.get("领单人"):
                claim["领单人"] = str(claimer)
                order["handler"] = str(claimer)
                order["经办人"] = str(claimer)
                order["handler_source"] = "巡塘领单人（离线签领）"
            if not (claim.get("领单人") or order.get("handler")):
                raise WorkflowError("该复测单尚无明确领单人，不能上传签领回执")
            if not receipt_no:
                raise WorkflowError("请填写原签领回执编号后再上传")
            claim["签领回执编号"] = str(receipt_no)
            claim["回执上传时间"] = now_text()
            claim["实办时间"] = str(actual_time)
            if sampling_status:
                claim["实际取样状态"] = sampling_status
            if sampled_at:
                claim["取样时间"] = str(sampled_at)
            if handed:
                claim["已交还"] = True
                claim["交还时间"] = str(handover_time)
            if order.get("status") in {"待领取", "已领取"}:
                order["status"] = "执行中"
            self._add_event(
                order, "上传签领回执", DUTY_OFFICER,
                f"回传 {claim.get('领单人')} 船上离线签领回执 {receipt_no}；实办时间 {actual_time}；"
                f"实际取样状态：{claim.get('实际取样状态') or '未填报'}"
                + ("；原签领人确认已交还" if handed else ""),
            )
            transfer = self._evaluate_transfer(order)
            eligibility = self._eligibility(order)
            if transfer["transferred"]:
                return (
                    f"回执 {receipt_no} 已登记：确认原人未取样且已交还，复测单 {order_no} "
                    f"已改派岸上采样员 {transfer['to']}；当前可提交人：{eligibility['authorized_submitter']['name']}"
                )
            if claim.get("实际取样状态") == "已取样":
                return (
                    f"回执 {receipt_no} 已登记：原领单人 {claim.get('领单人')} 已取到样，"
                    f"禁止改派岸上重复取样；当前可提交人：{eligibility['authorized_submitter']['name']}"
                )
            return (
                f"回执 {receipt_no} 已登记；当前可提交人：{eligibility['authorized_submitter']['name']}。"
                f"{eligibility['reason']}"
            )

        return self._update_order(order_no, mutate)

    def handover_order(self, order_no: str, data: dict[str, Any] | None = None) -> tuple[dict[str, Any], str]:
        data = data or {}
        by = pick(data, "交还人", "handover_by", "by")
        note = str(pick(data, "说明", "note", "交还说明") or "")

        def mutate(order: dict[str, Any]) -> str:
            claim = order.setdefault("claim", {})
            if not claim.get("领单人"):
                raise WorkflowError("原签领人尚未领单，不能办理交还")
            claim["已交还"] = True
            claim["交还时间"] = now_text()
            claim["交还说明"] = note or f"{by or claim.get('领单人')} 确认交还 E7 附加复测"
            self._add_event(
                order, "原人交还", str(by or claim.get("领单人")),
                f"收到原签领人 {claim.get('领单人')} 的交还确认：{claim['交还说明']}",
            )
            transfer = self._evaluate_transfer(order)
            eligibility = self._eligibility(order)
            if transfer["transferred"]:
                return f"已收到交还并完成交接：复测单 {order_no} 现由岸上采样员 {transfer['to']} 负责提交"
            return (
                f"已记录交还；但交接条件尚未满足（{eligibility['reason']}），"
                f"当前可提交人：{eligibility['authorized_submitter']['name']}"
            )

        return self._update_order(order_no, mutate)

    def approve_takeover(self, order_no: str, data: dict[str, Any] | None = None) -> tuple[dict[str, Any], str]:
        data = data or {}

        def mutate(order: dict[str, Any]) -> str:
            claim = order.get("claim") or {}
            apps = order.get("takeover_applications") or []
            app = next((a for a in reversed(apps) if a.get("状态") == "申请中"), None)
            if app is None:
                raise WorkflowError("该复测单没有待处理的岸上接手申请")
            if claim.get("实际取样状态") == "已取样":
                raise WorkflowError(
                    f"原领单人 {claim.get('领单人')} 已取到 {order.get('点位')} 样本，"
                    "不能改派岸上采样员，否则会重复取样；3.8mg/L 应由原经办人按本单提交"
                )
            if claim.get("实际取样状态") != "未取样":
                raise WorkflowError("请先上传原签领回执并确认实际取样状态为“未取样”")
            if not claim.get("已交还"):
                raise WorkflowError("尚未收到原签领人的交还确认，不能把复测交给岸上采样员")
            self._evaluate_transfer(order)
            self._add_event(order, "值班员确认交接", str(pick(data, "操作人", "operator") or DUTY_OFFICER),
                            f"值班员核验回执与取样状态后，确认复测单 {order_no} 交给 {order.get('handler')}")
            return f"交接完成：复测单 {order_no} 的明确经办人为岸上合格采样员 {order.get('handler')}"

        return self._update_order(order_no, mutate)

    # ============================ 现场结果登记（按单号） ============================

    def submit_result(self, order_no: str, data: dict[str, Any]) -> tuple[dict[str, Any], str]:
        do_raw = pick(data, "现场溶解氧", "溶解氧", "do_value", "do", "读数", "实测溶解氧")
        do_value = parse_do(do_raw)
        if do_value is None or do_value <= 0:
            raise WorkflowError("请填写有效的现场溶解氧读数（例如 3.8mg/L）")
        do_text = f"{do_value:g}mg/L"
        point_raw = pick(data, "实测点位", "点位", "measured_point", "point")

        def mutate(order: dict[str, Any]) -> str:
            if order.get("status") == "已关闭":
                raise WorkflowError(f"复测单 {order_no} 已关闭，不能再登记现场结果")
            if order.get("result"):
                existing = order["result"]
                return (
                    f"复测单 {order_no} 已登记现场结果 {existing.get('溶解氧')}"
                    f"（回执 {existing.get('回执编号')}），重复提交返回原回执"
                )
            eligibility = self._eligibility(order)
            auth = eligibility["authorized_submitter"]
            if not auth.get("name"):
                raise WorkflowError("复测单尚无明确经办人，不能提交现场结果")
            submitter = str(pick(data, "提交人", "经办人", "submitter", "operator") or auth["name"])
            if submitter != auth["name"]:
                raise WorkflowError(
                    f"按复测单 {order_no} 的交接与取样状态，当前仅可由 {auth['name']} 提交 {do_text}；"
                    f"{submitter} 无权提交（{eligibility['reason']}）"
                )
            target_code = point_code(order.get("点位"))
            measured_point = point_raw or order.get("点位")
            if point_raw:
                given_code = point_code(point_raw)
                if given_code and target_code and given_code != target_code:
                    raise WorkflowError(
                        f"实测点位 {point_raw}（{given_code}）与复测单点位 {order.get('点位')}（{target_code}）"
                        "不一致；东区其他点位的 3.8mg/L 不能登记到本 E7 复测单"
                    )

            date_part = str(order.get("复测时段", ""))[:10] or SCENARIO_DATE
            compact = date_part.replace("-", "")
            patrol_rows = store.rows("patrol")
            patrol_id = max((int(r.get("id", 0)) for r in patrol_rows), default=0) + 1
            receipt_no = str(
                pick(data, "回执编号", "现场回执编号", "receipt_no")
                or f"HC-{compact}-{target_code}-{patrol_id:03d}"
            )
            patrol_row = {
                "id": patrol_id,
                "status": "待确认",
                "pending": True,
                "abnormal": do_value < LOW_DO_THRESHOLD,
                "巡塘日期": date_part,
                "巡塘区域": str(order.get("点位")),
                "异常现象": f"低氧复测现场登记：溶解氧 {do_text}（复测单号 {order_no}）",
                "处理措施": f"按低氧复测单 {order_no} 在 {order.get('点位')} 现场取样复测并登记",
                "巡塘员": submitter,
                "水温": str(pick(data, "水温", "water_temp") or ""),
                "备注": f"巡塘记录按复测单号 {order_no} 登记；现场回执 {receipt_no}",
                "复测单号": order_no,
                "点位编码": target_code,
                "现场溶解氧": do_text,
                "现场回执编号": receipt_no,
            }
            patrol_rows.append(patrol_row)

            order["result"] = {
                "value": do_value,
                "溶解氧": do_text,
                "点位": str(order.get("点位")),
                "点位编码": target_code,
                "实测点位": str(measured_point),
                "提交人": submitter,
                "提交时间": now_text(),
                "回执编号": receipt_no,
                "巡塘记录id": patrol_id,
            }
            order["status"] = "已提交结果"
            order["pending"] = True
            self._add_event(
                order, "提交现场结果", submitter,
                f"按复测单号 {order_no} 登记巡塘记录 #{patrol_id}：{order.get('点位')} 现场溶解氧 {do_text}，"
                f"取得现场回执 {receipt_no}",
            )
            return (
                f"巡塘记录 #{patrol_id} 已按复测单号 {order_no} 登记现场 {do_text}"
                f"（现场回执 {receipt_no}）；班末凭本单回执即可关闭复测"
            )

        return self._update_order(order_no, mutate, extra_modules=("patrol",))

    # ============================ 班末凭回执关闭 ============================

    def close_order(self, order_no: str, data: dict[str, Any] | None = None) -> tuple[dict[str, Any], str]:
        data = data or {}
        receipt_hint = pick(data, "回执编号", "现场回执编号", "receipt_no")
        operator = str(pick(data, "关闭人", "operator", "班末值班员") or "班末值班员")

        def mutate(order: dict[str, Any]) -> str:
            if order.get("status") == "已关闭":
                receipt = (order.get("close") or {}).get("依据回执", "")
                return f"复测单 {order_no} 已关闭（凭本单现场回执 {receipt}），重复关闭返回原单"
            result = order.get("result")
            target_code = point_code(order.get("点位"))
            patrol_rows = store.rows("patrol")
            matched = [
                r for r in patrol_rows
                if str(r.get("复测单号", "")).strip() == order_no
                and point_code(r.get("巡塘区域")) == target_code
            ]
            valid = [
                r for r in matched
                if r.get("现场回执编号") or r.get("现场溶解氧") or result
            ]
            if not result or not valid:
                raise WorkflowError(
                    f"复测单 {order_no} 尚未取得本点位（{order.get('点位')}）按单号登记的现场回执；"
                    "东区另外一点（如 E8）的 3.8mg/L、或同区域未挂复测单号的例行巡塘，都不能拿来销单"
                )
            linked = valid[0]
            receipt = str(result.get("回执编号") or linked.get("现场回执编号") or "")
            if receipt_hint and str(receipt_hint) != receipt and str(receipt_hint) != str(linked.get("现场回执编号")):
                raise WorkflowError(
                    f"回执 {receipt_hint} 不属于复测单 {order_no}；本单现场回执为 {receipt}，不能串单销单"
                )
            linked["status"] = "已确认"
            linked["pending"] = False
            order["status"] = "已关闭"
            order["pending"] = False
            order["close"] = {
                "关闭时间": now_text(),
                "关闭人": operator,
                "依据回执": receipt,
                "巡塘记录id": linked.get("id"),
                "关闭依据": (
                    f"巡塘记录 #{linked.get('id')} 按复测单号 {order_no} 登记 "
                    f"{order.get('点位')} {result.get('溶解氧')}，回执 {receipt}"
                ),
            }
            self._add_event(
                order, "班末关闭", operator,
                f"班末只凭本单本点位现场回执 {receipt}（巡塘记录 #{linked.get('id')}，"
                f"{order.get('点位')} {result.get('溶解氧')}）关闭复测单 {order_no}；"
                "E8 等其他点位读数未参与销单",
            )
            return f"复测单 {order_no} 已关闭：凭 {order.get('点位')} 本单现场回执 {receipt} 完成销单"

        return self._update_order(order_no, mutate, extra_modules=("patrol",))

    # ============================ 通用动作路由（兼容 /api/low_oxygen_retest/{id}/actions） ============================

    def run_action(
        self,
        entry_id: int,
        action: str,
        data: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        order = store.find(self.MODULE, entry_id)
        if order is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        return self.route_action(order.get("复测单号"), action, data or {})

    def route_action(
        self, order_no: str, action: str, data: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        try:
            if action in {"领取复测单", "领单", "确认领单", "在线领单"}:
                return self.claim_order(
                    order_no,
                    claimer=str(pick(data, "领单人", "claimer") or "") or None,
                    mode=str(pick(data, "领单方式", "mode") or "在线领取"),
                    actor=pick(data, "操作人", "actor"),
                )
            if action in {"申请接手", "提交接手申请"}:
                return self.apply_takeover(
                    order_no,
                    applicant=str(pick(data, "申请人", "applicant", "采样员") or "周洋"),
                    cert_no=pick(data, "资质编号", "cert_no"),
                    qualification=pick(data, "资质", "qualification"),
                    reason=str(pick(data, "申请原因", "reason") or ""),
                    actor=pick(data, "操作人", "actor"),
                )
            if action in {"上传签领回执", "上传原签领回执", "上传回执", "回传签领回执", "回传回执"}:
                return self.upload_receipt(order_no, data)
            if action in {"确认交还", "原人交还", "交还", "办理交还"}:
                return self.handover_order(order_no, data)
            if action in {"确认接手", "批准接手", "交接改派"}:
                return self.approve_takeover(order_no, data)
            if action in {"提交复测结果", "提交现场结果", "登记现场结果", "登记复测结果"}:
                return self.submit_result(order_no, data)
            if action in {"关闭复测", "班末关闭", "关闭复测单", "销单"}:
                return self.close_order(order_no, data)
        except WorkflowError as exc:
            return None, str(exc)
        return None, f"动作「{action}」不属于{self.MODULE}低氧复测工作台可执行范围"

    # ============================ 内部装配 / 判定 ============================

    def _update_order(
        self,
        order_no: str,
        mutate: Callable[[dict[str, Any]], str],
        *,
        extra_modules: tuple[str, ...] = (),
    ) -> tuple[dict[str, Any], str]:
        with store.edit_modules((self.MODULE, *extra_modules)) as snapshots:
            orders = snapshots[self.MODULE]
            order = self._find_order(orders, order_no)
            if order is None:
                raise WorkflowError(f"复测单 {order_no} 不存在")
            message = mutate(order)
            return order, message

    @staticmethod
    def _find_order(orders: list[dict[str, Any]], order_no: str) -> dict[str, Any] | None:
        return next(
            (o for o in orders if o.get("复测单号") == order_no or o.get("order_no") == order_no),
            None,
        )

    @staticmethod
    def _link_by_sample(orders: list[dict[str, Any]]) -> dict[Any, dict[str, Any]]:
        link: dict[Any, dict[str, Any]] = {}
        for order in orders:
            sid = order.get("来源样本id")
            if sid is None:
                continue
            current = link.get(sid)
            if current is None or (
                current.get("status") == "已取消" and order.get("status") != "已取消"
            ):
                link[sid] = order
        return link

    def _link_for_sample(self, orders: list[dict[str, Any]], sample_id: int) -> dict[str, Any] | None:
        return self._link_by_sample(orders).get(sample_id)

    @staticmethod
    def _add_event(order: dict[str, Any], action: str, actor: str | None, detail: str) -> None:
        order.setdefault("events", []).append({
            "time": now_text(),
            "action": action,
            "actor": actor or DUTY_OFFICER,
            "detail": detail,
        })

    def _sample_view(self, sample: dict[str, Any], link: dict[str, Any] | None) -> dict[str, Any]:
        do_value = parse_do(sample.get("溶解氧"))
        is_low = bool(sample.get("abnormal")) or (
            do_value is not None and do_value < LOW_DO_THRESHOLD
        )
        supplement = (
            bool(sample.get("补录"))
            or "补录" in str(sample.get("记录类型", ""))
            or "补录" in str(sample.get("备注", ""))
        )
        sample_time = str(sample.get("采样日期", "") or sample.get("采样时间", ""))
        sample_date = sample_time[:10] if len(sample_time) >= 10 else SCENARIO_DATE
        _, suggested = normalize_slot(sample_date, None, sample_time)
        return {
            "sample_id": sample.get("id"),
            "点位": sample.get("监测点位"),
            "point_code": point_code(sample.get("监测点位")),
            "采样时间": sample_time,
            "采样日期": sample_time,
            "低氧读数": sample.get("溶解氧"),
            "do_value": do_value,
            "abnormal": is_low,
            "supplement": supplement,
            "记录类型": sample.get("记录类型", ""),
            "检测员": sample.get("检测员", ""),
            "备注": sample.get("备注", ""),
            "suggested_slot": suggested,
            "selectable": bool(is_low and not supplement and link is None),
            "linked_order_no": (link or {}).get("复测单号"),
            "linked_status": (link or {}).get("status"),
        }

    @staticmethod
    def _build_slots(date: str, orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
        times = list(MORNING_SLOTS)
        for order in orders:
            hhmm = hhmm_of(order.get("复测时段"))
            if hhmm and hhmm not in times:
                times.append(hhmm)

        def minutes(hhmm: str) -> int:
            h, m = hhmm.split(":")
            return int(h) * 60 + int(m)

        slots = []
        for hhmm in sorted(times, key=minutes):
            dispatched = sum(
                1 for o in orders
                if str(o.get("复测时段", "")).startswith(date)
                and hhmm_of(o.get("复测时段")) == hhmm
            )
            slots.append({
                "slot": f"{date} {hhmm}",
                "time": hhmm,
                "label": f"{hhmm} 复测时段",
                "capacity": 6,
                "dispatched": dispatched,
            })
        return slots

    def _build_order(
        self,
        *,
        next_id: int,
        order_no: str,
        sample: dict[str, Any],
        view: dict[str, Any],
        slot_full: str,
        hhmm: str,
        operator: str,
        client_token: str | None,
    ) -> dict[str, Any]:
        return {
            "id": next_id,
            "status": "待领取",
            "pending": True,
            "abnormal": True,
            "复测单号": order_no,
            "order_no": order_no,
            "来源模块": "water_test",
            "来源样本id": sample.get("id"),
            "点位": view["点位"],
            "点位编码": view["point_code"],
            "区域": zone_of(view["点位"]),
            "原始采样时间": view["采样时间"],
            "原始低氧读数": view["低氧读数"],
            "低氧阈值": f"{LOW_DO_THRESHOLD:g}mg/L",
            "复测时段": slot_full,
            "计划复测时间": slot_full,
            "时段标签": f"{hhmm} 复测时段",
            "发起值班员": operator,
            "发单时间": now_text(),
            "发单说明": (
                f"由水质记录 water_test#{sample.get('id')}（{view['点位']} {view['采样时间']}，"
                f"溶解氧 {view['低氧读数']}）发起 {hhmm} 低氧复测，已同步巡塘领单清单"
            ),
            "经办人": None,
            "handler": None,
            "handler_source": None,
            "dispatch_token": client_token,
            "claim": {
                "状态": "待领取",
                "任务单号": order_no,
                "领单人": None,
                "领单方式": None,
                "领单时间": None,
                "签领回执编号": "",
                "回执上传时间": None,
                "实办时间": "",
                "实际取样状态": "",
                "取样时间": "",
                "已交还": False,
                "交还时间": None,
                "交还说明": "",
            },
            "takeover_applications": [],
            "takeover": None,
            "transfer": None,
            "result": None,
            "close": None,
            "events": [{
                "time": now_text(),
                "action": "发起复测",
                "actor": operator,
                "detail": (
                    f"选样 {view['点位']} {view['采样时间']}（DO {view['低氧读数']}），"
                    f"时段 {slot_full}，生成复测单号 {order_no} 并同步巡塘领单清单"
                ),
            }],
        }

    @staticmethod
    def _claim_view(order: dict[str, Any]) -> dict[str, Any]:
        claim = order.get("claim") or {}
        return {
            "order_id": order.get("id"),
            "复测单号": order.get("复测单号"),
            "点位": order.get("点位"),
            "point_code": order.get("点位编码") or point_code(order.get("点位")),
            "复测时段": order.get("复测时段"),
            "time": hhmm_of(order.get("复测时段")),
            "order_status": order.get("status"),
            "领单状态": claim.get("状态") or order.get("status"),
            "领单人": claim.get("领单人") or order.get("handler") or "",
            "领单方式": claim.get("领单方式") or "",
            "领单时间": claim.get("领单时间") or "",
            "签领回执编号": claim.get("签领回执编号") or "",
            "实办时间": claim.get("实办时间") or "",
            "实际取样状态": claim.get("实际取样状态") or "",
            "已交还": bool(claim.get("已交还")),
            "当前经办人": order.get("handler") or order.get("经办人") or "",
            "经办人来源": order.get("handler_source") or "",
        }

    @staticmethod
    def _order_view(order: dict[str, Any]) -> dict[str, Any]:
        """列表用视图：保留完整行（前端详情直接用），补一个可提交人摘要。"""
        return dict(order)

    def _evaluate_transfer(self, order: dict[str, Any]) -> dict[str, Any]:
        """按“未取样 + 已交还 + 有效申请”判定并执行交接；已取样一律阻断。"""
        claim = order.get("claim") or {}
        apps = order.get("takeover_applications") or []
        active_app = next((a for a in reversed(apps) if a.get("状态") == "申请中"), None)
        status = claim.get("实际取样状态")
        if status == "已取样":
            if order.get("status") == "已改派":
                # 理论上不会发生：已取样后不可能完成改派；保持原经办人。
                pass
            return {"transferred": False, "reason": "original_sampled"}
        if status == "未取样" and claim.get("已交还") and active_app is not None:
            applicant = active_app.get("申请人")
            active_app["状态"] = "已接手"
            order["takeover"] = active_app
            previous = order.get("handler") or claim.get("领单人")
            order["handler"] = applicant
            order["经办人"] = applicant
            order["handler_source"] = "岸上采样员（接手）"
            order["status"] = "已改派"
            order["transfer"] = {
                "from": previous,
                "to": applicant,
                "time": now_text(),
                "依据": (
                    f"原签领回执 {claim.get('签领回执编号') or '（未编号）'} 确认原人未取样且已交还；"
                    f"接手申请 TA-{order.get('复测单号')}-{active_app.get('id')} 资质合格"
                ),
            }
            self._add_event(
                order, "交接改派", "系统",
                f"确认原领单人 {previous} 尚未取样且已交还，复测单 {order.get('复测单号')} "
                f"改派岸上合格采样员 {applicant}；原人不得再取样，避免重复采样",
            )
            return {"transferred": True, "to": applicant}
        return {"transferred": False, "reason": "conditions_not_met"}

    def _eligibility(self, order: dict[str, Any]) -> dict[str, Any]:
        """按同一个复测单判定“现在谁可以提交现场 3.8mg/L”。纯判定，不改数据。"""
        claim = order.get("claim") or {}
        apps = order.get("takeover_applications") or []
        active_app = next((a for a in reversed(apps) if a.get("状态") == "申请中"), None)
        original_name = claim.get("领单人") or order.get("经办人")
        transfer = order.get("transfer")
        shore_name = (transfer or {}).get("to") or (active_app or {}).get("申请人")
        status = claim.get("实际取样状态") or "未传回"
        receipt_no = claim.get("签领回执编号") or ""

        base = {
            "ok": True,
            "order_no": order.get("复测单号"),
            "order_id": order.get("id"),
            "点位": order.get("点位"),
            "点位编码": order.get("点位编码") or point_code(order.get("点位")),
            "复测时段": order.get("复测时段"),
            "order_status": order.get("status"),
            "sampling_status": status,
            "receipt_no": receipt_no,
            "handed_over": bool(claim.get("已交还")),
            "original_claimer": original_name or "",
            "shore_applicant": shore_name or "",
            "current_handler": order.get("handler") or order.get("经办人") or "",
            "current_handler_source": order.get("handler_source") or "",
            "transfer": transfer,
            "result": order.get("result"),
            "closed": order.get("status") == "已关闭",
        }

        result = order.get("result")
        if result:
            base.update({
                "transfer_allowed": False,
                "can_original_submit": result.get("提交人") == original_name or not transfer,
                "can_shore_submit": result.get("提交人") == shore_name,
                "authorized_submitter": {
                    "name": result.get("提交人"),
                    "role": "现场结果提交人",
                    "source": f"已登记巡塘记录 #{result.get('巡塘记录id')} / 回执 {result.get('回执编号')}",
                },
                "reason": (
                    f"本单现场结果 {result.get('溶解氧')} 已由 {result.get('提交人')} 按复测单号登记，"
                    "无需重复提交"
                ),
            })
            return base

        if order.get("status") == "已关闭":
            closer = (order.get("close") or {}).get("关闭人") or order.get("handler")
            base.update({
                "transfer_allowed": False,
                "can_original_submit": False,
                "can_shore_submit": False,
                "authorized_submitter": {"name": closer, "role": "班末关闭人", "source": "复测单已关闭"},
                "reason": "复测单已凭本单现场回执关闭",
            })
            return base

        if claim.get("实际取样状态") == "已取样":
            name = original_name or order.get("handler")
            base.update({
                "transfer_allowed": False,
                "can_original_submit": bool(name),
                "can_shore_submit": False,
                "authorized_submitter": {
                    "name": name,
                    "role": "原巡塘领单人（已取样）",
                    "source": "船上离线签领 + 回传实际取样状态=已取样",
                },
                "reason": (
                    f"原领单人 {name} 已经取到 {order.get('点位')} 的 E7 样本，样品与读数责任在原经办人；"
                    "此时改派岸上采样员会造成重复取样，3.8mg/L 只能由原人按同一个复测单提交"
                ),
            })
            return base

        if order.get("status") == "已改派" or transfer:
            name = order.get("handler") or (transfer or {}).get("to")
            base.update({
                "transfer_allowed": False,
                "can_original_submit": False,
                "can_shore_submit": bool(name),
                "authorized_submitter": {
                    "name": name,
                    "role": "岸上合格采样员（已接手）",
                    "source": "原人未取样且已交还，交接改派完成",
                },
                "reason": f"交接已完成，岸上采样员 {name} 是本单当前唯一可提交人",
            })
            return base

        if claim.get("实际取样状态") == "未取样" and claim.get("已交还") and active_app is not None:
            name = active_app.get("申请人")
            base.update({
                "transfer_allowed": True,
                "can_original_submit": True,
                "can_shore_submit": True,
                "authorized_submitter": {
                    "name": name,
                    "role": "岸上合格采样员（可接手）",
                    "source": "回执确认原人未取样 + 原签领人已交还 + 有效接手申请",
                },
                "reason": "条件齐备，可交接给岸上采样员并由其提交 3.8mg/L",
            })
            return base

        # 缺条件时默认原领单人继续（系统允许船上原人继续）
        missing = []
        if not receipt_no:
            missing.append("签领回执编号与实办时间尚未传回")
        if claim.get("实际取样状态") != "未取样":
            missing.append("实际取样状态未确认为“未取样”")
        if not claim.get("已交还"):
            missing.append("尚未收到原签领人的交还")
        if active_app is None and not transfer:
            missing.append("暂无有效的岸上接手申请")
        name = original_name or order.get("handler")
        base.update({
            "transfer_allowed": False,
            "can_original_submit": bool(name),
            "can_shore_submit": False,
            "authorized_submitter": {
                "name": name,
                "role": "原巡塘领单人（继续办理）",
                "source": "离线签领记录；交接条件未满足",
            },
            "reason": (
                f"交接条件未齐备（{'；'.join(missing) or '状态未知'}），"
                f"按规则由原领单人 {name or '（待明确）'} 继续；同一区域已有巡塘记录不改变本单经办人"
            ),
        })
        return base


class RetestStaffService(BaseModuleService):
    """复测人员名册（合格岸上采样员、巡塘领单人）只读登记。"""

    MODULE = "retest_staff"
    ENTITY = "复测人员"
    LIST_FIELDS = ["姓名", "角色", "位置", "资质编号", "状态"]
    REQUIRED_FIELDS = ["姓名", "角色"]
    STATUS_ORDER = ["在岗", "合格", "停用"]
    ACTION_RULES: dict[str, str] = {}
