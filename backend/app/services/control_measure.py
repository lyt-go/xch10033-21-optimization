"""管控措施领域服务：把续查联上的管控区域、移交状态和分段办理资格带进页面。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.supervision import (
    SEGMENTS,
    _current_holder,
    claim_segments,
    eligible_units,
    find_slip,
    restart_from_handover,
    slip_detail,
    slip_for_control,
    verify_segment,
)
from app.store import store

CONTROL_ACTIONS = ("领取东段", "领取西段", "领取东西两段", "提交东段核实",
                   "从共同交接再启动", "现场核实")


def _control_view(row: dict[str, Any]) -> dict[str, Any]:
    """一行管控档案合并续查联的分段状态；没有续查联时保持原字段。"""
    view = dict(row)
    slip = slip_for_control(row)
    if slip is None:
        return view
    detail = slip_detail(slip)
    view["续查联编号"] = detail["联编号"]
    view["管控区域"] = detail.get("管控区域") or "、".join(SEGMENTS)
    view["移交状态"] = detail.get("移交状态", "")
    view["东段状态"] = detail.get("东段状态", "")
    view["西段状态"] = detail.get("西段状态", "")
    view["可发起整改单位"] = detail.get("可发起整改单位", "")
    view["办理资格"] = detail.get("当前办理资格", {})
    view["当前办理资格"] = detail.get("当前办理资格", {})
    view["分段结算"] = detail.get("分段结算", {})
    view["原责任单位"] = detail.get("原责任单位", "")
    view["新责任单位"] = detail.get("新责任单位", "")
    view["可办理分段"] = {
        segment: eligible_units(slip, segment) for segment in SEGMENTS
    }
    view["分段记录"] = detail.get("分段记录", {})
    view["当前可办理分段"] = [
        segment for segment in SEGMENTS
        if not _segment_locked(slip, segment) and eligible_units(slip, segment)
    ]
    return view


def _segment_locked(slip: dict[str, Any], segment: str) -> bool:
    seg = slip.get("分段记录", {}).get(segment, {})
    return bool(_current_holder(seg)) or seg.get("结算状态") == "已结算"


def _refresh_controls(slip: dict[str, Any]) -> None:
    """把续查联状态同步回显到关联的管控措施行。

    只认显式联编号：同一地块同一排口可能先后建立多张续查联，不能再按
    「地块 + 排口 + 责任单位」泛匹配，否则新链会改写旧链的管控页面。
    """
    for row in store.rows("control_measure"):
        if row.get("续查联编号") == slip.get("联编号"):
            row["移交状态"] = slip.get("移交状态", "")
            row["管控区域"] = slip.get("管控区域", "、".join(SEGMENTS))


class ControlMeasureService(BaseModuleService):
    MODULE = "control_measure"
    ENTITY = "管控档案"
    OPERATION_TERM = "制定措施"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "关联地块", "区县", "排口", "管控类型", "管控区域", "管控范围", "管控措施",
        "责任单位", "执行人", "生效日期", "续查联编号", "备注说明",
    ]
    REQUIRED_FIELDS = ["关联地块", "管控类型", "管控范围"]
    STATUS_ORDER = ["待管控", "已管控", "管控中", "已解除", "已调整"]
    ACTION_RULES = {"制定措施": "已管控", "开始管控": "管控中", "监测运行": "已解除", "解除管控": "已调整"}
    NEGATIVE_ACTIONS = []

    def list_entries(
        self, *, filters: dict[str, str] | None = None, keyword: str | None = None,
        status: str | None = None, page: int = 1, size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        rows = [_control_view(row) for row in store.rows(self.MODULE)]
        for field, expected in (filters or {}).items():
            if field in self.LIST_FIELDS:
                rows = [
                    row for row in rows
                    if expected.casefold() in str(row.get(field, "")).casefold()
                ]
        if keyword:
            needle = keyword.casefold()
            rows = [
                row for row in rows
                if any(
                    needle in str(row.get(field, "")).casefold()
                    for field in ("关联地块", "区县", "排口", "管控区域", "责任单位", "续查联编号")
                )
            ]
        if status:
            rows = [row for row in rows if row.get("status") == status]
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        row = store.find(self.MODULE, entry_id)
        return _control_view(row) if row else None

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is None:
            return None, missing
        entry["区县"] = values.get("区县", "")
        entry["排口"] = values.get("排口", "")
        entry["续查联编号"] = values.get("续查联编号", "")
        entry["管控区域"] = values.get("管控区域") or entry.get("管控范围", "")
        return entry, missing

    def run_action_with_context(
        self,
        entry_id: int,
        action: str,
        *,
        unit: str | None = None,
        segments: list[str] | None = None,
        conclusion: str | None = None,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """管控页的续办入口：按续查联领取分段或提交现场核实。"""
        row = store.find(self.MODULE, entry_id)
        # 管控档案的 id 和续查联 id 属于不同序列，必须先按档案上的联编号定位。
        slip = (slip_for_control(row) if row else None) or find_slip(entry_id)
        if slip is None:
            return None, f"管控档案 {entry_id} 未关联监管续查联"
        slip_id = int(slip["id"])
        unit = unit or str(row.get("责任单位") if row else slip.get("新责任单位", ""))
        if action in ("领取东段", "领取西段", "领取东西两段"):
            wanted = {
                "领取东段": ["东段"], "领取西段": ["西段"], "领取东西两段": ["东段", "西段"],
            }[action]
            detail, message = claim_segments(slip_id, wanted, unit)
            if detail is None and wanted == ["东段"]:
                # 单独领取东段时若现场已核实，直接采用现场记录继续。
                from app.services.supervision import adopt_segment
                detail, message = adopt_segment(slip_id, "东段", unit)
        elif action in ("提交东段核实", "现场核实"):
            segment = next((s for s in (segments or ["东段"]) if s in SEGMENTS), "东段")
            # 管控页沿用档案上的执行责任单位；旧单位现场提交必须显式传 unit。
            detail, message, _ = verify_segment(
                slip_id, segment, unit, conclusion or "", remark or "")
        elif action == "从共同交接再启动":
            detail, message = restart_from_handover(slip_id, "东段", unit)
        elif action in ("采用东段核实",):
            from app.services.supervision import adopt_segment
            detail, message = adopt_segment(slip_id, "东段", unit)
        else:
            detail, message = self.run_action(entry_id, action)
            if detail is None:
                return None, message
            row = store.find(self.MODULE, entry_id)
            return _control_view(dict(row)) if row else detail, message
        if detail is not None and row is not None:
            _refresh_controls(slip)
            refreshed = store.find(self.MODULE, entry_id)
            return (_control_view(dict(refreshed)) if refreshed else detail), message
        return detail, message
