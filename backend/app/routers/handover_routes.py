"""过闸欠费交割路由：合并来款登记、分摊抵扣、验费回执与交割看板。

路径都在 /api/handover 之下，注册顺序须先于通用资源路由，
否则 /api/handover/board 会被 /{module}/{entry_id} 抢先匹配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services.lock_handover import LockHandoverService

router = APIRouter(prefix="/api/handover", tags=["过闸欠费交割"])
service = LockHandoverService()


class AllocationPlanItem(BaseModel):
    toll_fee_id: int
    amount: float
    shift: str = ""


class PaymentRegisterPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    plan: list[AllocationPlanItem] = Field(default_factory=list)


class AllocationPayload(BaseModel):
    toll_fee_id: int
    amount: float
    shift: str = ""


class ReceiptPayload(BaseModel):
    toll_fee_id: int


@router.get("/board")
def handover_board(
    from_shift: str = Query(default="早班"),
    to_shift: str = Query(default="中班"),
) -> dict[str, Any]:
    """交割看板：可验费、需补款、仍在复核的船，以及移交下一班时可查的金额。"""
    return service.board(from_shift, to_shift)


@router.post("/payments", response_model=ActionResult)
def register_payment(payload: PaymentRegisterPayload) -> ActionResult:
    """财务登记来款（可为合并来款），可同时给出分摊计划。"""
    entry, errors = service.register_payment(
        payload.values, [item.model_dump() for item in payload.plan])
    if errors:
        return ActionResult(ok=False, message="；".join(errors))
    return ActionResult(ok=True, message="来款已登记", entry=entry)


@router.post("/payments/{payment_id}/allocations", response_model=ActionResult)
def allocate_payment(payment_id: int, payload: AllocationPayload) -> ActionResult:
    """把来款的一部分分摊到某张收费票；超出来款余额即拒绝。"""
    row, error = service.allocate(
        payment_id, payload.toll_fee_id, payload.amount, payload.shift)
    if error:
        return ActionResult(ok=False, message=error)
    return ActionResult(ok=True, message="分摊已入账", entry=row)


@router.post("/receipts", response_model=ActionResult)
def issue_receipt(payload: ReceiptPayload) -> ActionResult:
    """对已出票且缴清的收费票开出船闸验费回执。"""
    receipt, error = service.issue_receipt(payload.toll_fee_id)
    if error:
        return ActionResult(ok=False, message=error)
    return ActionResult(ok=True, message="船闸验费回执已开出", entry=receipt)


@router.get("/declaration-check/{voyage_id}")
def declaration_check(voyage_id: int) -> dict[str, Any]:
    """过闸排班申报预检：航次收费票是否都有有效验费回执。"""
    ok, message = service.validate_declaration(voyage_id)
    return {"ok": ok, "message": message}
