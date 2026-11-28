"""过闸排班领域服务：关联航次，某航次在某船闸排班。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.lock_handover import LockHandoverService
from app.store import store

_handover = LockHandoverService()


class LockBookingService(BaseModuleService):
    MODULE = "lock_booking"
    ENTITY = "过闸申请"
    OPERATION_TERM = "申报过闸"
    LIST_FIELDS = ["船闸名称", "申请通过时间", "排队序号", "预计等候", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["船闸名称", "申请通过时间"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"申报过闸": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []

    REF_FIELDS = ["voyage_id"]

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "申报过闸":
            entry = store.find("lock_booking", entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            # 申报请求校验：航次收费票必须关联有效的船闸验费回执
            ok, message = _handover.validate_declaration(entry.get("voyage_id"))
            if not ok:
                return None, message
        return super().run_action(entry_id, action)

    def get_voyage(self, booking_id: int) -> dict[str, Any] | None:
        """获取过闸申请关联的航次。"""
        entry = store.find("lock_booking", booking_id)
        if entry and entry.get("voyage_id"):
            return store.find("voyage", entry["voyage_id"])
        return None