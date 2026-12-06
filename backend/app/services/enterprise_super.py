"""企业监管领域服务：保留检查编号、检查时企业名称和当时管控责任人。

已完成检查不能被后续移交改写：登记时记录的检查时企业、检查时管控责任人
在状态进入已检查/达标排放/超标排放/已处罚后冻结，原检查号始终可回看。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

COMPLETED_STATUSES = ("已检查", "达标排放", "超标排放", "已处罚")


def _next_check_number(rows: list[dict[str, Any]]) -> str:
    next_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    return f"SUP-2026-{next_id:04d}"


class EnterpriseSuperService(BaseModuleService):
    MODULE = "enterprise_super"
    ENTITY = "监管档案"
    OPERATION_TERM = "安排检查"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "检查编号", "企业名称", "所属行业", "监管地块", "区县", "排口",
        "排污类型", "排放达标", "责任单位", "监管人", "检查日期", "备注说明",
    ]
    REQUIRED_FIELDS = ["企业名称", "所属行业", "监管地块"]
    STATUS_ORDER = ["待检查", "已检查", "达标排放", "超标排放", "已处罚"]
    ACTION_RULES = {"安排检查": "已检查", "记录达标": "达标排放", "标记超标": "超标排放", "立案处罚": "已处罚"}
    NEGATIVE_ACTIONS = []

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is None:
            return None, missing
        rows = store.rows(self.MODULE)
        if not entry.get("检查编号"):
            entry["检查编号"] = _next_check_number(rows)
        entry.setdefault("责任单位", entry.get("企业名称", ""))
        entry.setdefault("区县", "")
        entry.setdefault("排口", "")
        return entry, missing

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry, message = super()._run_action(entry_id, action)
        if entry is None:
            return None, message
        if entry.get("status") in COMPLETED_STATUSES:
            # 冻结检查当时的归属，责任移交不会改写历史检查。
            entry["检查时企业名称"] = entry.get("检查时企业名称") or entry.get("企业名称", "")
            entry["检查时管控责任人"] = entry.get("检查时管控责任人") or entry.get("监管人", "")
        return entry, message
