"""过闸欠费交割测试：合并来款、验费回执与班次交割看板。

场景：闸口本班（早班）最后一档准备放行时，财务收到一笔 150 元合并来款，
对应本班 100 元已出票和下一班（中班）预计 80 元票。
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

_voyage_seq = [100]


def _create(module: str, fields: dict) -> int:
    resp = client.post(f"/api/{module}", json={"values": fields})
    assert resp.status_code == 200, f"创建 {module} 失败: {resp.text}"
    data = resp.json()
    assert data["ok"], f"创建 {module}: {data.get('message')}"
    return data["entry"]["id"]


def _action(module: str, entry_id: int, action: str) -> dict:
    resp = client.post(f"/api/{module}/{entry_id}/actions", json={"action": action})
    assert resp.status_code == 200
    return resp.json()


def _make_voyage() -> int:
    _voyage_seq[0] += 1
    return _create("voyage", {
        "航次编号": f"HAND-VOY-{_voyage_seq[0]}",
        "计划开航": "2026-11-28", "预计到达": "2026-11-29",
    })


def _make_ticket(voyage_id: int, amount: float, shift: str, issued: bool) -> int:
    ticket_id = _create("toll_fee", {
        "费用类型": "过闸费", "计费标准": "按闸次", "应缴金额": amount,
        "缴费期限": "2026-11-28", "voyage_id": voyage_id, "所属班次": shift,
    })
    if issued:
        result = _action("toll_fee", ticket_id, "确认缴费")
        assert result["ok"], f"出票失败: {result.get('message')}"
    return ticket_id


def _register_payment(amount: float, plan: list[dict] | None = None) -> int:
    resp = client.post("/api/handover/payments", json={
        "values": {
            "来款编号": f"PAY-TEST-{amount}", "付款方": "测试船务",
            "到账金额": amount, "到账时间": "2026-11-28 11:20", "所属班次": "早班",
        },
        "plan": plan or [],
    })
    data = resp.json()
    assert data["ok"], f"登记来款失败: {data.get('message')}"
    return data["entry"]["id"]


def _allocate(payment_id: int, toll_fee_id: int, amount: float, shift: str) -> dict:
    resp = client.post(f"/api/handover/payments/{payment_id}/allocations",
                       json={"toll_fee_id": toll_fee_id, "amount": amount, "shift": shift})
    return resp.json()


def _board() -> dict:
    resp = client.get("/api/handover/board", params={"from_shift": "早班", "to_shift": "中班"})
    assert resp.status_code == 200
    return resp.json()


# ── 主场景：150 元合并来款跨两个班次 ────────────────────────────────

def test_merged_payment_split_across_two_shifts():
    voyage_now = _make_voyage()
    voyage_next = _make_voyage()
    ticket_now = _make_ticket(voyage_now, 100, "早班", issued=True)    # 本班已出票
    ticket_next = _make_ticket(voyage_next, 80, "中班", issued=False)  # 下一班预计票

    # 财务收到 150 元合并来款，先抵扣本班票 100 元
    payment_id = _register_payment(150, [{"toll_fee_id": ticket_now, "amount": 100, "shift": "早班"}])

    board = _board()
    # 核对一：当前可验费的航次是本班航次，下一班航次不在列
    assert any(row["voyage_id"] == voyage_now for row in board["verifiable"])
    assert not any(row["voyage_id"] == voyage_next for row in board["verifiable"])
    # 核对二：余款 50 元（150 - 100）
    payment = next(row for row in board["payments"] if row["id"] == payment_id)
    assert payment["amount"] == 150
    assert payment["allocated"] == 100
    assert payment["balance"] == 50

    # 本班票缴清，开出船闸验费回执，回执对应实际航次
    resp = client.post("/api/handover/receipts", json={"toll_fee_id": ticket_now})
    assert resp.json()["ok"]
    assert resp.json()["entry"]["voyage_id"] == voyage_now

    # 交割：余款 50 元挂到下一班预计票
    result = _allocate(payment_id, ticket_next, 50, "中班")
    assert result["ok"], result.get("message")

    board = _board()
    # 核对三：交给下一班时可查——预计 80、已挂 50、待补 30
    carry = next(row for row in board["carry_over"] if row["toll_fee_id"] == ticket_next)
    assert carry["amount"] == 80
    assert carry["paid"] == 50
    assert carry["shortfall"] == 30
    # 下一班的船进入需补款名单
    assert any(row["toll_fee_id"] == ticket_next and row["shortfall"] == 30
               for row in board["needs_supplement"])


# ── 规则：同一笔到账不能被两班各抵扣一遍 ─────────────────────────────

def test_same_payment_cannot_be_deducted_twice():
    voyage_now = _make_voyage()
    voyage_next = _make_voyage()
    ticket_now = _make_ticket(voyage_now, 100, "早班", issued=True)
    ticket_next = _make_ticket(voyage_next, 80, "中班", issued=False)
    payment_id = _register_payment(150, [{"toll_fee_id": ticket_now, "amount": 100, "shift": "早班"}])

    # 下一班试图按全额 80 再抵一次：余额只剩 50，拒绝
    result = _allocate(payment_id, ticket_next, 80, "中班")
    assert not result["ok"]
    assert "同一笔到账不能被两个班次各抵扣一遍" in result["message"]

    # 抵 50 成功；再抵 1 元也拒绝（余额已尽）
    assert _allocate(payment_id, ticket_next, 50, "中班")["ok"]
    result = _allocate(payment_id, ticket_next, 1, "中班")
    assert not result["ok"]
    assert "同一笔到账" in result["message"]


# ── 规则：回执必须对应实际通行船的航次和收费票 ────────────────────────

def test_receipt_requires_issued_ticket_and_binds_voyage():
    voyage_next = _make_voyage()
    ticket_next = _make_ticket(voyage_next, 80, "中班", issued=False)
    payment_id = _register_payment(80, [{"toll_fee_id": ticket_next, "amount": 80, "shift": "中班"}])

    # 预计票即使缴足也不能开回执：还没出票
    resp = client.post("/api/handover/receipts", json={"toll_fee_id": ticket_next})
    assert not resp.json()["ok"]
    assert "必须对应实际通行船的航次和收费票" in resp.json()["message"]

    # 出票后开回执，航次取自收费票
    assert _action("toll_fee", ticket_next, "确认缴费")["ok"]
    resp = client.post("/api/handover/receipts", json={"toll_fee_id": ticket_next})
    assert resp.json()["ok"]
    assert resp.json()["entry"]["voyage_id"] == voyage_next
    assert resp.json()["entry"]["金额"] == 80


# ── 规则：实缴不足不能用另一航次的同额记录补成结清 ─────────────────────

def test_cannot_settle_with_other_voyage_same_amount_record():
    # 航次 A：80 元票缴清，已开回执
    voyage_a = _make_voyage()
    ticket_a = _make_ticket(voyage_a, 80, "早班", issued=True)
    payment_a = _register_payment(80, [{"toll_fee_id": ticket_a, "amount": 80, "shift": "早班"}])
    assert client.post("/api/handover/receipts", json={"toll_fee_id": ticket_a}).json()["ok"]

    # 航次 B：同样 80 元票，只缴了 50
    voyage_b = _make_voyage()
    ticket_b = _make_ticket(voyage_b, 80, "中班", issued=True)
    payment_b = _register_payment(50, [{"toll_fee_id": ticket_b, "amount": 50, "shift": "中班"}])

    # 尽管存在 A 的同额结清记录，B 仍不能开回执
    resp = client.post("/api/handover/receipts", json={"toll_fee_id": ticket_b})
    assert not resp.json()["ok"]
    assert "不能用另一航次的同额记录补成结清" in resp.json()["message"]

    # 也不能挪用 A 的来款补 B：A 的来款已全额分摊，余额为 0
    result = _allocate(payment_a, ticket_b, 30, "中班")
    assert not result["ok"]
    assert "同一笔到账" in result["message"]

    # B 的过闸申报同样被拦下
    booking_b = _create("lock_booking", {
        "船闸名称": "三峡船闸", "申请通过时间": "2026-11-28 20:00", "voyage_id": voyage_b,
    })
    result = _action("lock_booking", booking_b, "申报过闸")
    assert not result["ok"]
    assert "验费回执" in result["message"]


# ── 规则：过闸排班申报校验收费票关联的验费回执 ────────────────────────

def test_declaration_validates_ticket_receipt():
    # 缴清且有回执的航次：申报通过
    voyage_ok = _make_voyage()
    ticket_ok = _make_ticket(voyage_ok, 100, "早班", issued=True)
    _register_payment(100, [{"toll_fee_id": ticket_ok, "amount": 100, "shift": "早班"}])
    assert client.post("/api/handover/receipts", json={"toll_fee_id": ticket_ok}).json()["ok"]
    booking_ok = _create("lock_booking", {
        "船闸名称": "三峡船闸", "申请通过时间": "2026-11-28 12:00", "voyage_id": voyage_ok,
    })
    result = _action("lock_booking", booking_ok, "申报过闸")
    assert result["ok"], result.get("message")

    # 未登记收费票的航次：申报拒绝
    voyage_none = _make_voyage()
    booking_none = _create("lock_booking", {
        "船闸名称": "三峡船闸", "申请通过时间": "2026-11-28 12:30", "voyage_id": voyage_none,
    })
    result = _action("lock_booking", booking_none, "申报过闸")
    assert not result["ok"]
    assert "未登记收费票" in result["message"]


# ── 看板：种子数据即 150 元场景的交割结果 ────────────────────────────

def test_seed_board_shows_merged_payment_scenario():
    board = _board()
    # 可验费：早班 TOLL-0004（100 元已缴清，回执已开）
    verifiable = next(row for row in board["verifiable"] if row["登记编号"] == "TOLL-0004")
    assert verifiable["paid"] == 100
    assert verifiable["回执编号"] == "RCPT-2026-0001"
    # 需补款：中班 TOLL-0005（预计 80，已挂 50，待补 30）
    supplement = next(row for row in board["needs_supplement"] if row["登记编号"] == "TOLL-0005")
    assert supplement["paid"] == 50
    assert supplement["shortfall"] == 30
    # 移交中班可查金额：50
    carry = next(row for row in board["carry_over"] if row["登记编号"] == "TOLL-0005")
    assert carry["paid"] == 50
    # 来款台账：150 元合并来款已全额分摊
    payment = next(row for row in board["payments"] if row["来款编号"] == "PAY-2026-0001")
    assert payment["amount"] == 150
    assert payment["allocated"] == 150
    assert payment["balance"] == 0
