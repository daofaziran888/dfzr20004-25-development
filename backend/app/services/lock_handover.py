"""过闸欠费交割领域服务：合并来款分摊、船闸验费回执与班次交割看板。

业务规则：
- 同一笔到账不能被两个班次各抵扣一遍：分摊台账全局共享来款余额，超余额分摊直接拒绝。
- 船闸验费回执必须对应实际通行船的航次和收费票：只给已出票且缴清的收费票开回执，
  回执航次取自收费票本身，不允许手工指定。
- 实缴不足时不能用另一航次的同额记录补成结清：每张票的实缴只统计分摊到本票的金额。
- 过闸排班的申报请求校验收费票关联的船闸验费回执（lock_booking 调 validate_declaration）。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

SHIFTS = ["早班", "中班", "夜班"]


def _money(value: Any) -> float:
    return round(float(value or 0), 2)


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class LockHandoverService(BaseModuleService):
    MODULE = "lock_handover"
    ENTITY = "来款"
    OPERATION_TERM = "登记到账"
    LIST_FIELDS = ["来款编号", "付款方", "到账金额", "到账时间", "所属班次",
                   "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["来款编号", "付款方", "到账金额"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记到账": "待确认", "交割下班": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []

    # ── 登记与动作 ────────────────────────────────────────────────

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        try:
            values = {**values, "到账金额": _money(values.get("到账金额"))}
        except (TypeError, ValueError):
            return None, ["到账金额"]
        return super().create_entry(values)

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "交割下班":
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            if entry.get("status") == "草稿":
                return None, "来款尚未登记到账，不能交割下班"
        return super().run_action(entry_id, action)

    # ── 台账查询 ────────────────────────────────────────────────

    def _allocations(self) -> list[dict[str, Any]]:
        return store.rows("fee_allocation")

    def _receipts(self) -> list[dict[str, Any]]:
        return store.rows("fee_receipt")

    def payment_allocated(self, payment_id: int) -> float:
        return _money(sum(
            _money(row.get("分摊金额"))
            for row in self._allocations()
            if row.get("payment_id") == payment_id
        ))

    def payment_balance(self, payment: dict[str, Any]) -> float:
        return _money(_money(payment.get("到账金额")) - self.payment_allocated(_as_int(payment.get("id")) or 0))

    def ticket_paid(self, toll_fee_id: int) -> float:
        """某张收费票的实缴：只统计分摊到本票的金额，不混其他航次的记录。"""
        return _money(sum(
            _money(row.get("分摊金额"))
            for row in self._allocations()
            if row.get("toll_fee_id") == toll_fee_id
        ))

    def valid_receipt_for(self, toll_fee_id: int) -> dict[str, Any] | None:
        for receipt in self._receipts():
            if receipt.get("toll_fee_id") == toll_fee_id and receipt.get("status") == "有效":
                return receipt
        return None

    # ── 财务：登记合并来款（可带分摊计划） ──────────────────────────

    def register_payment(
        self,
        values: dict[str, Any],
        plan: list[dict[str, Any]] | None = None,
    ) -> tuple[dict[str, Any] | None, list[str]]:
        try:
            amount = _money(values.get("到账金额"))
        except (TypeError, ValueError):
            return None, ["到账金额必须是数字"]
        if amount <= 0:
            return None, ["到账金额必须大于 0"]
        planned: list[tuple[int, float, str]] = []
        for item in plan or []:
            toll_fee_id = _as_int(item.get("toll_fee_id"))
            try:
                alloc_amount = _money(item.get("amount"))
            except (TypeError, ValueError):
                return None, ["分摊计划格式不正确"]
            if toll_fee_id is None:
                return None, ["分摊计划格式不正确"]
            shift = str(item.get("shift") or values.get("所属班次") or "")
            planned.append((toll_fee_id, alloc_amount, shift))
        if planned and _money(sum(item[1] for item in planned)) > amount:
            return None, [f"分摊计划合计超出到账金额 {amount} 元"]
        entry, missing = self.create_entry({**values, "到账金额": amount})
        if entry is None:
            return None, missing
        for toll_fee_id, alloc_amount, shift in planned:
            _, error = self.allocate(int(entry["id"]), toll_fee_id, alloc_amount, shift)
            if error:
                # 任一笔分摊失败则整单撤销，不留下半截来款
                store.rows(self.MODULE).remove(entry)
                allocations = self._allocations()
                allocations[:] = [row for row in allocations if row.get("payment_id") != entry["id"]]
                return None, [error]
        return entry, []

    # ── 财务：把来款分摊到收费票 ──────────────────────────────────

    def allocate(
        self,
        payment_id: int,
        toll_fee_id: int,
        amount: Any,
        shift: str = "",
    ) -> tuple[dict[str, Any] | None, str | None]:
        payment = store.find(self.MODULE, payment_id)
        if payment is None or payment.get("status") == "已撤回":
            return None, f"来款 {payment_id} 不存在或已撤回"
        ticket = store.find("toll_fee", toll_fee_id)
        if ticket is None or ticket.get("status") == "已撤回":
            return None, f"收费票 {toll_fee_id} 不存在或已撤回"
        try:
            amount = _money(amount)
        except (TypeError, ValueError):
            return None, "分摊金额必须是数字"
        if amount <= 0:
            return None, "分摊金额必须大于 0"
        balance = self.payment_balance(payment)
        if amount > balance:
            return None, (
                f"同一笔到账不能被两个班次各抵扣一遍：来款 {payment.get('来款编号')} "
                f"到账 {_money(payment.get('到账金额'))} 元，余额 {balance} 元，本次申请 {amount} 元"
            )
        due = _money(ticket.get("应缴金额"))
        paid = self.ticket_paid(toll_fee_id)
        if _money(paid + amount) > due:
            return None, (
                f"收费票 {ticket.get('登记编号')} 应缴 {due} 元、已缴 {paid} 元，"
                f"再分摊 {amount} 元超出应缴"
            )
        rows = self._allocations()
        row = {
            "id": max((int(item.get("id", 0)) for item in rows), default=0) + 1,
            "status": "已确认",
            "pending": False,
            "abnormal": False,
            "payment_id": payment_id,
            "toll_fee_id": toll_fee_id,
            "分摊金额": amount,
            "班次": shift or str(payment.get("所属班次") or ""),
            "备注说明": "",
        }
        rows.append(row)
        if not ticket.get("所属班次"):
            ticket["所属班次"] = row["班次"]
        return row, None

    # ── 财务：开出船闸验费回执 ────────────────────────────────────

    def issue_receipt(self, toll_fee_id: int) -> tuple[dict[str, Any] | None, str | None]:
        ticket = store.find("toll_fee", toll_fee_id)
        if ticket is None or ticket.get("status") == "已撤回":
            return None, f"收费票 {toll_fee_id} 不存在或已撤回"
        if ticket.get("status") != "已确认":
            return None, (
                f"收费票 {ticket.get('登记编号')} 尚未出票："
                "船闸验费回执必须对应实际通行船的航次和收费票"
            )
        existing = self.valid_receipt_for(toll_fee_id)
        if existing is not None:
            return existing, None
        due = _money(ticket.get("应缴金额"))
        paid = self.ticket_paid(toll_fee_id)
        if paid < due:
            return None, (
                f"收费票 {ticket.get('登记编号')} 实缴 {paid} 元不足应缴 {due} 元，"
                "不能用另一航次的同额记录补成结清"
            )
        rows = self._receipts()
        next_id = max((int(item.get("id", 0)) for item in rows), default=0) + 1
        receipt = {
            "id": next_id,
            "status": "有效",
            "pending": False,
            "abnormal": False,
            "回执编号": f"RCPT-2026-{next_id:04d}",
            "toll_fee_id": toll_fee_id,
            "voyage_id": ticket.get("voyage_id"),
            "vessel_id": ticket.get("vessel_id"),
            "金额": due,
            "开出班次": str(ticket.get("所属班次") or ""),
            "备注说明": "",
        }
        rows.append(receipt)
        return receipt, None

    # ── 闸口：过闸申报校验（供 lock_booking 调用） ──────────────────

    def validate_declaration(self, voyage_id: Any) -> tuple[bool, str]:
        if voyage_id in (None, ""):
            return False, "申报未通过：过闸申请未关联航次"
        voyage = store.find("voyage", _as_int(voyage_id) or 0)
        if voyage is None:
            return False, "申报未通过：航次不存在"
        tickets = [
            row for row in store.rows("toll_fee")
            if row.get("voyage_id") == voyage.get("id") and row.get("status") != "已撤回"
        ]
        if not tickets:
            return False, f"申报未通过：航次 {voyage.get('航次编号')} 未登记收费票"
        for ticket in tickets:
            ticket_id = _as_int(ticket.get("id")) or 0
            receipt = self.valid_receipt_for(ticket_id)
            if receipt is None:
                paid = self.ticket_paid(ticket_id)
                return False, (
                    f"申报未通过：收费票 {ticket.get('登记编号')} 缺少有效船闸验费回执"
                    f"（实缴 {paid} 元/应缴 {_money(ticket.get('应缴金额'))} 元）"
                )
            if receipt.get("voyage_id") != voyage.get("id"):
                return False, "申报未通过：验费回执航次与申报航次不符"
        return True, "验费通过，可以申报过闸"

    # ── 交割看板 ────────────────────────────────────────────────

    def board(self, from_shift: str, to_shift: str) -> dict[str, Any]:
        shifts = {from_shift, to_shift}
        tickets = [
            row for row in store.rows("toll_fee")
            if row.get("status") != "已撤回" and row.get("所属班次") in shifts
        ]
        verifiable: list[dict[str, Any]] = []
        needs_supplement: list[dict[str, Any]] = []
        under_review: list[dict[str, Any]] = []
        for ticket in tickets:
            row = self._board_row(ticket)
            if row["paid"] >= row["amount"] and ticket.get("status") == "已确认":
                verifiable.append(row)  # 已出票且缴清：可验费
            elif row["paid"] < row["amount"]:
                needs_supplement.append(row)  # 实缴不足：需要补款
            else:
                under_review.append(row)  # 钱已缴足但票未出：仍在复核
        payments: list[dict[str, Any]] = []
        for payment in store.rows(self.MODULE):
            if payment.get("status") == "已撤回":
                continue
            allocated = self.payment_allocated(_as_int(payment.get("id")) or 0)
            payments.append({
                "id": payment.get("id"),
                "来款编号": payment.get("来款编号"),
                "付款方": payment.get("付款方"),
                "所属班次": payment.get("所属班次"),
                "status": payment.get("status"),
                "amount": _money(payment.get("到账金额")),
                "allocated": allocated,
                "balance": _money(_money(payment.get("到账金额")) - allocated),
            })
        review_payments = [row for row in payments if row["balance"] > 0]
        carry_over = [
            self._board_row(row) for row in store.rows("toll_fee")
            if row.get("status") != "已撤回" and row.get("所属班次") == to_shift
        ]
        received = _money(sum(row["amount"] for row in payments if row["所属班次"] == from_shift))
        allocated_total = _money(sum(row["allocated"] for row in payments if row["所属班次"] == from_shift))
        carried = _money(sum(
            _money(row.get("分摊金额")) for row in self._allocations() if row.get("班次") == to_shift
        ))
        return {
            "from_shift": from_shift,
            "to_shift": to_shift,
            "verifiable": verifiable,
            "needs_supplement": needs_supplement,
            "under_review": under_review,
            "payments": payments,
            "review_payments": review_payments,
            "carry_over": carry_over,
            "receipts": [row for row in self._receipts() if row.get("status") == "有效"],
            "totals": {
                "received": received,
                "allocated": allocated_total,
                "balance": _money(received - allocated_total),
                "carried_to_next": carried,
            },
        }

    def _board_row(self, ticket: dict[str, Any]) -> dict[str, Any]:
        voyage_id = _as_int(ticket.get("voyage_id"))
        voyage = store.find("voyage", voyage_id) if voyage_id is not None else None
        vessel = None
        vessel_id = _as_int((voyage or {}).get("vessel_id")) or _as_int(ticket.get("vessel_id"))
        if vessel_id is not None:
            vessel = store.find("vessel", vessel_id)
        ticket_id = _as_int(ticket.get("id")) or 0
        amount = _money(ticket.get("应缴金额"))
        paid = self.ticket_paid(ticket_id)
        receipt = self.valid_receipt_for(ticket_id)
        return {
            "toll_fee_id": ticket.get("id"),
            "登记编号": ticket.get("登记编号"),
            "voyage_id": ticket.get("voyage_id"),
            "航次编号": voyage.get("航次编号") if voyage else "—",
            "船名": vessel.get("船名") if vessel else "—",
            "所属班次": ticket.get("所属班次", ""),
            "ticket_status": ticket.get("status"),
            "amount": amount,
            "paid": paid,
            "shortfall": _money(max(amount - paid, 0)),
            "receipt_id": receipt.get("id") if receipt else None,
            "回执编号": receipt.get("回执编号") if receipt else None,
        }
