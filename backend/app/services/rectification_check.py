"""整改检查实例：现场核实后进入整改的唯一记录，按续查联 + 分段查重。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class RectificationCheckService(BaseModuleService):
    MODULE = "rectification_check"
    ENTITY = "整改检查"
    OPERATION_TERM = "登记整改检查"
    LIST_FIELDS = [
        "检查编号", "续查联编号", "分段", "关联地块", "区县", "排口",
        "原检查编号", "责任单位", "核实单位", "核实结论", "核实日期",
        "发起整改单位", "备注说明",
    ]
    REQUIRED_FIELDS = ["续查联编号", "分段", "关联地块", "责任单位"]
    STATUS_ORDER = ["待整改", "整改中", "已整改", "已办结"]
    ACTION_RULES = {"开始整改": "整改中", "完成整改": "已整改", "办结整改": "已办结"}
    NEGATIVE_ACTIONS = []

    def _create_entry(self, values):
        # 现场核实记录只能由续查联动作生成，直接登记一律拒绝，避免绕过唯一性。
        return None, ["整改检查只能由监管续查联现场核实生成，不能手工登记"]

    def create_entry_with_context(self, values):
        entry, missing = self._create_entry(values)
        return entry, missing, False
