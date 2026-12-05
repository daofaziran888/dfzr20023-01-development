"""低氧复测工作台专用接口。

路由前缀 /api/retest，提供工作台聚合快照、幂等发单、巡塘领单、
离线签领回执回传、岸上接手交接、按单号登记现场结果与班末凭回执关闭。

注意：本路由必须在通用资源路由 /api/{module} 之前注册，
否则 /api/retest/workbench 这类两段路径会被 /api/{module}/{entry_id} 抢先匹配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException

from app.services.low_oxygen_retest import LowOxygenRetestService, WorkflowError

router = APIRouter(prefix="/api/retest", tags=["低氧复测工作台"])

svc = LowOxygenRetestService()


def envelope(order: dict[str, Any] | None, message: str, **extra: Any) -> dict[str, Any]:
    return {
        "ok": True,
        "message": message,
        "order": order,
        "order_no": (order or {}).get("复测单号"),
        **extra,
    }


def action_response(call: Any) -> dict[str, Any]:
    try:
        order, message = call()
    except WorkflowError as exc:
        return {"ok": False, "message": str(exc)}
    return envelope(order, message)


@router.get("/workbench")
def workbench(date: str = "2026-12-05") -> dict[str, Any]:
    """工作台首屏：未办样本、复测时段、复测单、巡塘领单清单、合格采样员与统计。"""
    return svc.workbench_snapshot(date)


@router.get("/samples")
def samples_board(date: str = "2026-12-05") -> dict[str, Any]:
    """复测页面的样本选择区：点位、采样时间、低氧读数与可选状态。"""
    return svc.sample_board(date)


@router.get("/slots")
def slots(date: str = "2026-12-05") -> dict[str, Any]:
    return {"ok": True, "date": date, "slots": svc.workbench_snapshot(date)["slots"]}


@router.get("/claim-list")
def claim_list() -> dict[str, Any]:
    """巡塘领单清单：发单结果同步到这里，巡塘人员按单领取。"""
    items = svc.claim_list()
    return {"ok": True, "items": items, "total": len(items)}


@router.get("/orders")
def list_orders(status: str | None = None) -> dict[str, Any]:
    items, total = svc.list_orders(status)
    return {"ok": True, "items": items, "total": total}


@router.get("/orders/{order_no}")
def get_order(order_no: str) -> dict[str, Any]:
    order = svc.get_order_no(order_no)
    if order is None:
        raise HTTPException(status_code=404, detail=f"复测单 {order_no} 不存在")
    return {"ok": True, "order": order, "eligibility": svc.who_can_submit(order_no)}


@router.get("/orders/{order_no}/who-can-submit")
def who_can_submit(order_no: str) -> dict[str, Any]:
    """按同一个 E7 复测单查询当前谁可以提交现场 3.8mg/L。"""
    eligibility = svc.who_can_submit(order_no)
    if eligibility is None:
        raise HTTPException(status_code=404, detail=f"复测单 {order_no} 不存在")
    return eligibility


@router.get("/orders/{order_no}/submitter")
def submitter_alias(order_no: str) -> dict[str, Any]:
    return who_can_submit(order_no)


@router.post("/dispatch")
def dispatch(body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """值班员选样发起复测；按来源样本幂等，断线重试只返回原复测单号。"""
    try:
        requests = body.get("items")
        if not requests:
            sid = body.get("sample_id") or body.get("样本id") or body.get("来源样本id")
            if sid is None:
                raise WorkflowError("请选择需要发起复测的低氧异常样本")
            requests = [body]
        normalized: list[dict[str, Any]] = []
        for raw in requests:
            sid = raw.get("sample_id") or raw.get("样本id") or raw.get("来源样本id")
            if sid is None:
                raise WorkflowError("发单请求缺少来源样本 id")
            normalized.append({
                "sample_id": sid,
                "slot": raw.get("slot") or raw.get("复测时段") or raw.get("复测时间") or raw.get("time"),
                "client_token": raw.get("client_token") or body.get("client_token"),
            })
        results = svc.dispatch_many(
            normalized,
            operator=body.get("operator") or body.get("值班员") or "值班员·林岚",
        )
    except WorkflowError as exc:
        return {"ok": False, "message": str(exc)}
    except (ValueError, TypeError):
        return {"ok": False, "message": "样本编号或复测时段格式不正确"}
    first = results[0]
    return {
        "ok": True,
        "message": "；".join(r["message"] for r in results),
        "results": results,
        "order": first["order"],
        "order_no": first["order_no"],
        "created": first["created"],
        "count": len(results),
    }


@router.post("/orders/{order_no}/claim")
def claim_order(order_no: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """巡塘人员从领单清单领取复测任务；已被领取时重复请求只返回原单。"""
    return action_response(lambda: svc.claim_order(
        order_no,
        claimer=body.get("claimer") or body.get("领单人"),
        mode=body.get("mode") or body.get("领单方式") or "在线领取",
        actor=body.get("actor") or body.get("操作人"),
    ))


@router.post("/orders/{order_no}/takeover-apply")
@router.post("/orders/{order_no}/takeover/apply")
def apply_takeover(order_no: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """岸上合格采样员申请接手同一复测单。"""
    return action_response(lambda: svc.apply_takeover(
        order_no,
        applicant=body.get("applicant") or body.get("申请人") or body.get("采样员"),
        cert_no=body.get("cert_no") or body.get("资质编号"),
        qualification=body.get("qualification") or body.get("资质"),
        reason=body.get("reason") or body.get("申请原因") or "",
        actor=body.get("actor") or body.get("操作人"),
    ))


@router.post("/orders/{order_no}/receipt")
@router.post("/orders/{order_no}/receipt/upload")
def upload_receipt(order_no: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """上传原签领回执编号、实办时间与实际取样状态；满足条件时自动判定交接。"""
    return action_response(lambda: svc.upload_receipt(order_no, body))


@router.post("/orders/{order_no}/handover")
def handover(order_no: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """原签领人确认交还复测任务。"""
    return action_response(lambda: svc.handover_order(order_no, body))


@router.post("/orders/{order_no}/takeover-approve")
@router.post("/orders/{order_no}/takeover/approve")
def approve_takeover(order_no: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """值班员核验后确认交接（同样强制“未取样 + 已交还”闸门）。"""
    return action_response(lambda: svc.approve_takeover(order_no, body))


@router.post("/orders/{order_no}/result")
@router.post("/orders/{order_no}/submit-result")
def submit_result(order_no: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """按复测单号登记现场溶解氧（如 3.8mg/L）到巡塘记录，仅当前授权经办人可提交。"""
    return action_response(lambda: svc.submit_result(order_no, body))


@router.post("/orders/{order_no}/close")
def close_order(order_no: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """班末只用本单本点位取得的现场回执关闭复测；串单/他点读数一律拒绝。"""
    return action_response(lambda: svc.close_order(order_no, body))
