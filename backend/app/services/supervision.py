"""监管续查联领域逻辑：责任移交、分段办理资格、现场核实与整改检查。

核心约束：
* 续查联绑定「地块 + 区县 + 排口 + 原检查编号」，接收单位必须在地块和排口
  上都登记过；同企业在其他区的同名排口不能接收。
* 东段在交接期由原、新两家责任单位共同具备核实资格；西段已明确交给新单位。
* 同一分段最多一份「当前办理资格」，交接中的东段与已移交的西段分别结算。
* 现场只允许一条核实记录进入整改检查，重复提交会被拒绝。
* 已完成检查原企业和当时管控责任人保持不变，任何时候都能按原检查号回看。
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

SLIP_MODULE = "supervision_slip"
CHECK_MODULE = "rectification_check"
CONTROL_MODULE = "control_measure"
ENTERPRISE_MODULE = "enterprise_super"

SEGMENTS = ("东段", "西段")
EAST, WEST = SEGMENTS
COMPLETED_CHECK_STATUSES = ("已检查", "达标排放", "超标排放", "已处罚")
VERIFIED_STATUSES = ("现场已核实", "已采用")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _today() -> str:
    return date.today().isoformat()


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def find_slip(slip_id: int | str) -> dict[str, Any] | None:
    try:
        wanted = int(slip_id)
    except (TypeError, ValueError):
        wanted = None
    for row in store.rows(SLIP_MODULE):
        if wanted is not None and int(row.get("id", 0)) == wanted:
            return row
        if str(row.get("联编号")) == str(slip_id):
            return row
    return None


def find_slip_by_check(check_number: str) -> dict[str, Any] | None:
    if not check_number:
        return None
    return next(
        (row for row in store.rows(SLIP_MODULE) if row.get("原检查编号") == check_number),
        None,
    )


def slips_by_check(check_number: str) -> list[dict[str, Any]]:
    if not check_number:
        return []
    return [row for row in store.rows(SLIP_MODULE) if row.get("原检查编号") == check_number]


def find_check(check_number: str) -> dict[str, Any] | None:
    if not check_number:
        return None
    return next(
        (row for row in store.rows(ENTERPRISE_MODULE) if row.get("检查编号") == check_number),
        None,
    )


def slips_for(plot: str, outfall: str, unit: str | None = None) -> list[dict[str, Any]]:
    rows = [
        row for row in store.rows(SLIP_MODULE)
        if row.get("关联地块") == plot and row.get("排口") == outfall
    ]
    if unit:
        rows = [
            row for row in rows
            if unit in (row.get("原责任单位"), row.get("新责任单位"), row.get("可发起整改单位"))
        ]
    return rows


def slip_for_control(row: dict[str, Any]) -> dict[str, Any] | None:
    """管控措施行关联的续查联：优先显式联编号，再按地块和排口兜底。"""
    if row.get("续查联编号"):
        return find_slip(row["续查联编号"])
    unit = row.get("责任单位")
    candidates = [
        slip for slip in slips_for(row.get("关联地块", ""), row.get("排口", ""))
        if unit in (slip.get("原责任单位"), slip.get("新责任单位"))
    ]
    return max(candidates, key=lambda item: int(item.get("id", 0)), default=None)


def unit_for_check(check: dict[str, Any]) -> str:
    return str(check.get("责任单位") or check.get("企业名称") or "")


def unit_is_registered(unit: str, plot: str, outfall: str, district: str = "") -> bool:
    """单位必须在同一地块、同一排口登记过；区县也参与匹配。"""
    for row in store.rows(ENTERPRISE_MODULE):
        names = {str(row.get("企业名称") or ""), str(row.get("责任单位") or "")}
        if unit not in names:
            continue
        if row.get("监管地块") != plot or row.get("排口") != outfall:
            continue
        if district and row.get("区县") and row.get("区县") != district:
            continue
        return True
    return False


def same_outfall_other_district(unit: str, plot: str, outfall: str, district: str) -> bool:
    """同企业、同名排口，但不在当前地块/区县，用于给出明确拒绝原因。"""
    for row in store.rows(ENTERPRISE_MODULE):
        names = {str(row.get("企业名称") or ""), str(row.get("责任单位") or "")}
        if unit not in names:
            continue
        if row.get("排口") == outfall and row.get("区县") != district:
            return True
    return False


def segment_record(slip: dict[str, Any], segment: str) -> dict[str, Any]:
    return slip.setdefault("分段记录", {}).setdefault(segment, {})


def _east_is_joint(seg: dict[str, Any]) -> bool:
    """东段尚未被新单位采用、也尚未结算，仍属共同交接。"""
    return not seg.get("采用单位") and seg.get("结算状态") != "已结算"


def eligible_units(slip: dict[str, Any], segment: str) -> list[str]:
    seg = slip.setdefault("分段记录", {}).get(segment, {})
    new_unit = str(slip.get("新责任单位") or "")
    old_unit = str(slip.get("原责任单位") or "")
    if seg.get("结算状态") == "已结算":
        return []
    if segment == EAST and _east_is_joint(seg):
        return [unit for unit in (old_unit, new_unit) if unit]
    # 西段已明确交给新单位；东段被采用（或交接结束）后也归新单位继续。
    return [new_unit] if new_unit else []


def _segment_is_settled(seg: dict[str, Any]) -> bool:
    return seg.get("结算状态") == "已结算"


def _active_qualifier(seg: dict[str, Any]) -> str | None:
    """页面展示的当前办理资格：已采用的核实记录也是新单位的有效凭证。"""
    if seg.get("办理资格单位") and seg.get("办理资格状态") in ("有效", "已采用"):
        return str(seg["办理资格单位"])
    return None


def _current_holder(seg: dict[str, Any]) -> str | None:
    """仍占用「未完成复查」的唯一办理资格；已采用表示现场部分已完成。"""
    if seg.get("办理资格单位") and seg.get("办理资格状态") == "有效":
        return str(seg["办理资格单位"])
    return None


def segment_state_text(seg: dict[str, Any]) -> str:
    if _segment_is_settled(seg):
        return "已结算"
    if seg.get("核实状态") == "已采用":
        return f"已采用{seg.get('核实单位') or ''}现场核实"
    if seg.get("核实状态") == "现场已核实":
        return f"{seg.get('核实单位') or ''}现场已核实"
    qualifier = _current_holder(seg)
    if qualifier:
        return f"{qualifier}办理中"
    return seg.get("核实状态") or "待复查"


def _refresh_slip(slip: dict[str, Any]) -> dict[str, Any]:
    segs = slip.setdefault("分段记录", {})
    east = segs.setdefault(EAST, {})
    west = segs.setdefault(WEST, {})
    slip["东段状态"] = segment_state_text(east)
    slip["西段状态"] = segment_state_text(west)
    slip["当前办理资格"] = {}
    for segment, seg in ((EAST, east), (WEST, west)):
        if seg.get("办理资格单位") and seg.get("办理资格状态") in ("有效", "已采用"):
            slip["当前办理资格"][segment] = seg["办理资格单位"]
    slip["分段结算"] = {
        segment: ("已结算" if _segment_is_settled(seg) else "未结算")
        for segment, seg in ((EAST, east), (WEST, west))
    }

    new_unit = str(slip.get("新责任单位") or "")
    east_verified = east.get("核实状态") in VERIFIED_STATUSES
    west_verified = west.get("核实状态") in VERIFIED_STATUSES
    initiated = any(seg.get("发起整改时间") for seg in (east, west))
    adopted = any(seg.get("采用单位") for seg in (east, west))
    occupied = any(_current_holder(seg) for seg in (east, west))

    # 可发起整改的单位：现场核实完成后由承接整改的新单位发起。
    if new_unit and (east_verified or west_verified):
        slip["可发起整改单位"] = new_unit
    elif any(_current_holder(seg) == new_unit for seg in (east, west)):
        slip["可发起整改单位"] = new_unit
    elif _current_holder(east):
        slip["可发起整改单位"] = _current_holder(east)
    elif _current_holder(west):
        slip["可发起整改单位"] = _current_holder(west)
    else:
        slip["可发起整改单位"] = ""

    all_settled = _segment_is_settled(east) and _segment_is_settled(west)
    if all_settled:
        status = "已办结"
    elif initiated:
        status = "待整改"
    elif east.get("核实状态") == "现场已核实" and not east.get("采用单位"):
        status = "东段已核实"
    elif adopted or occupied or east_verified or west_verified or slip.get("已启动"):
        status = "交接中"
    elif slip.get("原责任单位") and slip.get("新责任单位"):
        # 两家责任单位已经建立共管交接，即处于交接期。
        status = "交接中"
    else:
        status = "待交接"
    slip["status"] = status
    if status == "已办结":
        slip["移交状态"] = "已办结"
    elif status == "待交接":
        slip["移交状态"] = "交接中"
    elif adopted or initiated:
        slip["移交状态"] = "已交接"
    else:
        slip["移交状态"] = "交接中"
    slip["pending"] = status != "已办结"
    slip["abnormal"] = any(
        seg.get("核实状态") == "现场已核实" and not _segment_is_settled(seg)
        for seg in (east, west)
    )
    slip["管控区域"] = "、".join(SEGMENTS)
    return slip


def slip_detail(slip: dict[str, Any]) -> dict[str, Any]:
    """续查联对外视图：旧登记、分段、当前办理资格和谁可发起整改一次给全。"""
    _refresh_slip(slip)
    detail = dict(slip)
    detail["分段记录"] = {
        segment: dict(seg) for segment, seg in slip.get("分段记录", {}).items()
    }
    detail["可办理分段"] = [
        segment for segment in SEGMENTS
        if not _segment_is_settled(slip["分段记录"].get(segment, {}))
        and eligible_units(slip, segment)
    ]
    detail["可结算分段"] = [
        segment for segment in SEGMENTS
        if not _segment_is_settled(slip["分段记录"].get(segment, {}))
        and (
            _current_holder(slip["分段记录"].get(segment, {}))
            or slip["分段记录"].get(segment, {}).get("核实状态") in VERIFIED_STATUSES
            or slip["分段记录"].get(segment, {}).get("结算状态") == "已结算"
        )
    ]
    detail["旧登记"] = slip.get("旧登记") or ""
    return detail


def _ensure_segment(slip: dict[str, Any], segment: str) -> dict[str, Any]:
    seg = segment_record(slip, segment)
    seg.setdefault("归属单位", "共同交接" if segment == EAST else slip.get("新责任单位", ""))
    seg.setdefault("可核实单位", eligible_units(slip, segment))
    seg.setdefault("核实状态", "待核实" if segment == EAST else "待复查")
    seg.setdefault("结算状态", "未结算")
    return seg


def create_handover(values: dict[str, Any]) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
    """建立共管交接：校验接收单位、保留原检查、生成续查联和新单位检查。"""
    check_number = str(values.get("原检查编号") or "").strip()
    new_unit = str(values.get("新责任单位") or "").strip()
    if not check_number or not new_unit:
        return None, "原检查编号和新责任单位不能为空", {}

    old_check = find_check(check_number)
    if old_check is None:
        return None, f"原检查编号 {check_number} 不存在或已归档", {}
    if find_slip_by_check(check_number):
        return None, f"检查 {check_number} 已建立监管续查联，不能重复移交", {}

    plot = str(old_check.get("监管地块") or "")
    outfall = str(old_check.get("排口") or "")
    district = str(old_check.get("区县") or "")
    old_unit = unit_for_check(old_check)
    if not plot or not outfall:
        return None, f"原检查 {check_number} 缺少监管地块或排口，无法建立续查联", {}
    if new_unit == old_unit:
        return None, "新旧责任单位不能是同一家", {}
    if not unit_is_registered(new_unit, plot, outfall, district):
        if same_outfall_other_district(new_unit, plot, outfall, district):
            return None, (
                "只有所选地块和排口对应的企业可以收到此次复查；"
                f"{new_unit}在另一个区的同名排口不接受此联"
            ), {}
        return None, (
            f"所选地块 {plot} 和排口 {outfall} 未登记责任单位 {new_unit}，不能接收此次复查"
        ), {}

    with store.edit_many([ENTERPRISE_MODULE, SLIP_MODULE, CONTROL_MODULE, CHECK_MODULE]):
        checks = store.rows(ENTERPRISE_MODULE)
        slips = store.rows(SLIP_MODULE)
        controls = store.rows(CONTROL_MODULE)

        new_check_id = _next_id(checks)
        new_check_number = f"SUP-2026-{new_check_id:04d}"
        if any(row.get("检查编号") == new_check_number for row in checks):
            new_check_number = f"SUP-{new_check_id:04d}-RE"

        slip_id = _next_id(slips)
        slip_number = f"LINK-2026-{slip_id:04d}"
        old_company = str(old_check.get("企业名称") or old_unit)
        new_check = {
            "id": new_check_id, "status": "待检查", "pending": True, "abnormal": False,
            "检查编号": new_check_number, "企业名称": new_unit,
            "所属行业": next(
                (row.get("所属行业") for row in checks if row.get("企业名称") == new_unit),
                old_check.get("所属行业", ""),
            ),
            "监管地块": plot, "区县": district, "排口": outfall,
            "排污类型": old_check.get("排污类型", ""), "排放达标": "待检查",
            "责任单位": new_unit, "监管人": "", "检查日期": "",
            "原检查编号": check_number, "续查联编号": slip_number,
            "检查时企业名称": "", "检查时管控责任人": "",
            "备注说明": f"承接 {check_number} 的{outfall}复查（{slip_number}）",
        }
        checks.append(new_check)
        if old_check.get("status") in COMPLETED_CHECK_STATUSES:
            # 移交不能改写已完成检查：把检查当时的归属冻结在原检查上。
            old_check["检查时企业名称"] = (
                old_check.get("检查时企业名称") or old_check.get("企业名称", "")
            )
            old_check["检查时管控责任人"] = (
                old_check.get("检查时管控责任人") or old_check.get("监管人", "")
            )

        slip = {
            "id": slip_id, "status": "交接中", "pending": True, "abnormal": False,
            "联编号": slip_number, "原检查编号": check_number,
            "关联地块": plot, "区县": district, "排口": outfall,
            "原责任单位": old_unit, "新责任单位": new_unit,
            "管控区域": "、".join(SEGMENTS), "移交状态": "交接中",
            "旧登记": (
                f"{check_number} / {old_company} / "
                f"管控责任人 {old_check.get('监管人', '') or '未登记'} / "
                f"检查日期 {old_check.get('检查日期', '') or '未登记'}"
            ),
            "备注说明": str(values.get("备注说明") or f"{old_unit} 向 {new_unit} 移交{outfall}复查"),
        }
        slip["分段记录"] = {
            EAST: {
                "归属单位": "共同交接", "可核实单位": [old_unit, new_unit],
                "核实状态": "待核实", "办理资格单位": "", "办理资格时间": "",
                "办理资格状态": "未领取", "结算状态": "未结算", "整改检查编号": "",
            },
            WEST: {
                "归属单位": new_unit, "可核实单位": [new_unit],
                "核实状态": "待复查", "办理资格单位": "", "办理资格时间": "",
                "办理资格状态": "未领取", "结算状态": "未结算", "整改检查编号": "",
            },
        }
        _refresh_slip(slip)
        slips.append(slip)

        control = {
            "id": _next_id(controls), "status": "管控中",
            "pending": False, "abnormal": False,
            "关联地块": plot, "区县": district, "排口": outfall,
            "管控类型": "风险管控", "管控区域": "、".join(SEGMENTS),
            "管控范围": "、".join(SEGMENTS), "管控措施": "按续查联分段复查",
            "责任单位": new_unit, "执行人": "", "生效日期": _today(),
            "续查联编号": slip_number, "移交状态": "交接中",
            "备注说明": str(values.get("备注说明") or f"承接{slip_number}分段复查"),
        }
        controls.append(control)

    return slip_detail(find_slip(slip_id) or slip), "监管续查联已建立，新单位检查已生成", {
        "检查": find_check(new_check_number),
        "管控措施": control,
    }


def _validation(slip: dict[str, Any], segment: str, unit: str) -> tuple[dict[str, Any] | None, str]:
    if segment not in SEGMENTS:
        return None, f"分段「{segment}」不属于本续查联，只支持东段、西段"
    if not unit:
        return None, "必须指定办理单位（原责任单位或新责任单位）"
    if unit not in eligible_units(slip, segment):
        return None, (
            f"按当前移交状态，{unit} 不能办理{segment}；"
            f"可办理单位：{'、'.join(eligible_units(slip, segment)) or '无'}"
        )
    seg = _ensure_segment(slip, segment)
    if _segment_is_settled(seg):
        return None, f"{segment}已结算，未完成复查只能保留一份当前办理资格"
    return seg, ""


def claim_segments(
    slip_id: int | str, segments: list[str], unit: str,
) -> tuple[dict[str, Any] | None, str]:
    """领取分段办理资格。

    同一分段已有其他单位未完成的当前资格时拒绝；现场已核实的东段不再重复
    发资格，留给新单位「采用东段核实」，但同一请求里的西段仍可正常领取。
    """
    wanted = [segment for segment in SEGMENTS if segment in segments]
    if not wanted:
        return None, "请选择东段或西段"
    with store.edit_many([SLIP_MODULE, ENTERPRISE_MODULE]):
        slip = find_slip(slip_id)
        if slip is None:
            return None, f"监管续查联 {slip_id} 不存在"
        claimed: list[str] = []
        skipped: list[str] = []
        for segment in wanted:
            if segment not in SEGMENTS:
                return None, f"分段「{segment}」不属于本续查联"
            if unit not in eligible_units(slip, segment):
                return None, (
                    f"按当前移交状态，{unit} 不能办理{segment}；"
                    f"可办理单位：{'、'.join(eligible_units(slip, segment)) or '无'}"
                )
            seg = _ensure_segment(slip, segment)
            if _segment_is_settled(seg):
                return None, f"{segment}已结算，未完成复查只能保留一份当前办理资格"
            holder = _current_holder(seg)
            if holder and holder != unit:
                return None, (
                    f"同一项未完成复查最多一份当前办理资格：{segment}已由{holder}办理，"
                    f"{unit} 不能重复领取"
                )
            if seg.get("核实状态") in VERIFIED_STATUSES:
                skipped.append(segment)
                continue
            if holder == unit:
                continue
            seg["办理资格单位"] = unit
            seg["办理资格时间"] = _now()
            seg["办理资格状态"] = "有效"
            if seg.get("核实状态") in (None, "", "待复查"):
                seg["核实状态"] = "待核实" if segment == EAST else "办理中"
            seg["可核实单位"] = eligible_units(slip, segment)
            claimed.append(segment)
        if claimed:
            slip["已启动"] = True
        _refresh_slip(slip)
        messages = []
        if claimed:
            messages.append(f"{unit} 已领取{'、'.join(claimed)}办理资格")
        if skipped:
            messages.append(
                f"{'、'.join(skipped)}已有现场核实记录，不再重复发资格；"
                f"可由{unit}采用核实记录继续"
            )
        if skipped and EAST in skipped:
            # 现场已核实的东段不再发资格，直接由新单位采用核实记录继续。
            error = _adopt_in_transaction(slip, EAST, unit)
            if error:
                return None, error
            messages = [f"{unit} 已采用{_ensure_segment(slip, EAST).get('核实单位')}的东段现场核实记录"]
            if claimed:
                messages.insert(0, f"{unit} 已领取{'、'.join(claimed)}办理资格")
            return slip_detail(slip), "；".join(messages)
        if not claimed and not skipped:
            messages.append(f"{unit} 已持有本次办理资格")
        return slip_detail(slip), "；".join(messages)



def claim_segment(
    slip_id: int | str, segment: str, unit: str,
) -> tuple[dict[str, Any] | None, str]:
    return claim_segments(slip_id, [segment], unit)


def restart_from_handover(
    slip_id: int | str, segment: str, unit: str,
) -> tuple[dict[str, Any] | None, str]:
    """东段没有现场记录时，从共同交接重新启动核实。"""
    with store.edit_many([SLIP_MODULE, ENTERPRISE_MODULE]):
        slip = find_slip(slip_id)
        if slip is None:
            return None, f"监管续查联 {slip_id} 不存在"
        if segment != EAST:
            return None, "共同交接只适用于东段；西段已明确交给新单位，按领取西段办理"
        _, error = _validation(slip, segment, unit)
        if error:
            return None, error
        seg = _ensure_segment(slip, segment)
        if seg.get("核实状态") in VERIFIED_STATUSES:
            return None, (
                f"东段已有现场核实记录（{seg.get('整改检查编号') or '已核实'}），"
                f"可直接采用，无需重新启动"
            )
        holder = _current_holder(seg)
        if holder and holder != unit:
            return None, f"东段已有当前办理资格：{holder}"
        seg["办理资格单位"] = unit
        seg["办理资格时间"] = _now()
        seg["办理资格状态"] = "有效"
        seg["核实状态"] = "待核实"
        seg["可核实单位"] = eligible_units(slip, segment)
        slip["已启动"] = True
        _refresh_slip(slip)
        return slip_detail(slip), f"东段已从共同交接重新启动，{unit} 可提交现场核实"


def verify_segment(
    slip_id: int | str, segment: str, unit: str,
    conclusion: str = "", remark: str = "",
) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
    """现场核实。一个分段只允许一条记录进入整改检查。"""
    with store.edit_many([SLIP_MODULE, ENTERPRISE_MODULE, CHECK_MODULE]):
        slip = find_slip(slip_id)
        if slip is None:
            return None, f"监管续查联 {slip_id} 不存在", None
        seg, error = _validation(slip, segment, unit)
        if error:
            return None, error, None

        checks = store.rows(CHECK_MODULE)
        existing = next(
            (
                row for row in checks
                if row.get("续查联编号") == slip.get("联编号") and row.get("分段") == segment
            ),
            None,
        )
        if existing or seg.get("核实状态") in VERIFIED_STATUSES:
            record_no = (existing or {}).get("检查编号") or seg.get("整改检查编号") or ""
            return None, (
                f"现场仅允许一次记录进入整改检查：{segment}已有核实记录"
                f"{('（' + str(record_no) + '）') if record_no else ''}"
            ), None

        new_check_id = _next_id(checks)
        record_no = f"RECT-2026-{new_check_id:04d}"
        record = {
            "id": new_check_id, "status": "待整改", "pending": True, "abnormal": False,
            "检查编号": record_no, "续查联编号": slip["联编号"], "分段": segment,
            "关联地块": slip["关联地块"], "区县": slip.get("区县", ""),
            "排口": slip["排口"], "原检查编号": slip["原检查编号"],
            "责任单位": slip["新责任单位"], "核实单位": unit,
            "核实结论": conclusion or f"{segment}现场核实完成，进入整改检查",
            "核实日期": _today(), "发起整改单位": "", "发起整改时间": "",
            "备注说明": remark or f"{unit} 于现场核实{segment}；{slip['新责任单位']}承接整改",
        }
        checks.append(record)

        seg["核实状态"] = "现场已核实"
        seg["核实单位"] = unit
        seg["核实结论"] = record["核实结论"]
        seg["核实时间"] = _now()
        seg["整改检查编号"] = record_no
        # 现场核实结束即释放当前办理资格，未完成复查留给承接整改的新单位。
        if _current_holder(seg):
            seg["办理资格状态"] = "已释放"
            seg["释放时间"] = _now()
        slip["已启动"] = True
        _refresh_slip(slip)
        return slip_detail(slip), f"{segment}核实已记录，进入整改检查 {record_no}", record


def adopt_segment(
    slip_id: int | str, segment: str, unit: str,
) -> tuple[dict[str, Any] | None, str]:
    """新单位承接东段时，直接采用现场已完成的核实记录。"""
    with store.edit_many([SLIP_MODULE, ENTERPRISE_MODULE, CHECK_MODULE]):
        slip = find_slip(slip_id)
        if slip is None:
            return None, f"监管续查联 {slip_id} 不存在"
        error = _adopt_in_transaction(slip, segment, unit)
        if error:
            return None, error
        return slip_detail(slip), f"{unit} 已采用{_ensure_segment(slip, segment).get('核实单位')}的{segment}现场核实记录"


def _adopt_in_transaction(slip: dict[str, Any], segment: str, unit: str) -> str:
    """采用核实的纯事务逻辑；返回空串表示成功，避免嵌套写事务。"""
    if segment not in SEGMENTS:
        return f"分段「{segment}」不属于本续查联"
    if unit not in eligible_units(slip, segment):
        return f"当前移交状态下 {unit} 不能办理{segment}"
    seg = _ensure_segment(slip, segment)
    if _segment_is_settled(seg):
        return f"{segment}已结算，不能再采用核实记录"
    if seg.get("核实状态") not in VERIFIED_STATUSES:
        return f"{segment}尚无现场核实记录，请先提交核实或从共同交接重新启动"
    if seg.get("核实状态") == "已采用" and seg.get("采用单位") == unit:
        return ""
    holder = _current_holder(seg)
    if holder and holder != unit:
        return (
            f"同一项未完成复查最多一份当前办理资格：{segment}已由{holder}办理，"
            f"{unit} 不能同时采用"
        )
    seg["核实状态"] = "已采用"
    seg["采用单位"] = unit
    seg["采用时间"] = _now()
    seg["办理资格单位"] = unit
    seg["办理资格时间"] = _now()
    seg["办理资格状态"] = "已采用"
    slip["已启动"] = True
    _refresh_slip(slip)
    return ""


def settle_segment(
    slip_id: int | str, segment: str, unit: str = "",
) -> tuple[dict[str, Any] | None, str]:
    """按分段结算；东段和西段互不影响。"""
    with store.edit_many([SLIP_MODULE, ENTERPRISE_MODULE]):
        slip = find_slip(slip_id)
        if slip is None:
            return None, f"监管续查联 {slip_id} 不存在"
        if segment not in SEGMENTS:
            return None, f"分段「{segment}」不属于本续查联"
        seg = _ensure_segment(slip, segment)
        if _segment_is_settled(seg):
            return slip_detail(slip), f"{segment}已经结算"
        effective = {
            _current_holder(seg), seg.get("核实单位"), seg.get("采用单位"),
        }
        effective = {value for value in effective if value}
        if not effective:
            return None, f"{segment}尚无办理或核实记录，不能结算"
        if unit and unit not in effective:
            return None, f"{unit} 不是{segment}的有效办理责任人，不能结算"
        seg["结算状态"] = "已结算"
        seg["结算时间"] = _now()
        seg["结算单位"] = unit or _current_holder(seg) or seg.get("采用单位") or seg.get("核实单位")
        if _current_holder(seg):
            seg["办理资格状态"] = "已结算"
        _refresh_slip(slip)
        settled_east = seg.get("结算状态") if segment == EAST else None
        detail = slip_detail(slip)
        return detail, (
            f"{segment}已结算；东段{'已' if detail['分段结算'][EAST] == '已结算' else '未'}结算，"
            f"西段{'已' if detail['分段结算'][WEST] == '已结算' else '未'}结算"
        )


def initiate_rectification(
    slip_id: int | str, segments: list[str], unit: str,
) -> tuple[dict[str, Any] | None, str, list[dict[str, Any]]]:
    """由当前有效责任人就已核实分段发起整改。"""
    wanted = [segment for segment in SEGMENTS if segment in segments]
    if not wanted:
        return None, "请选择东段或西段", []
    with store.edit_many([SLIP_MODULE, CHECK_MODULE, ENTERPRISE_MODULE]):
        slip = find_slip(slip_id)
        if slip is None:
            return None, f"监管续查联 {slip_id} 不存在", []
        checks = store.rows(CHECK_MODULE)
        messages: list[str] = []
        records: list[dict[str, Any]] = []
        for segment in wanted:
            seg = _ensure_segment(slip, segment)
            effective = {
                _current_holder(seg), seg.get("采用单位"), seg.get("核实单位"),
                slip.get("可发起整改单位"),
            }
            effective = {value for value in effective if value}
            if unit not in effective:
                return None, (
                    f"{unit} 不是{segment}当前有效责任人；当前可发起整改："
                    f"{slip.get('可发起整改单位') or '尚未明确'}"
                ), []
            record = next(
                (
                    row for row in checks
                    if row.get("续查联编号") == slip.get("联编号") and row.get("分段") == segment
                ),
                None,
            )
            if record is None:
                return None, f"{segment}尚未完成现场核实，不能发起整改", []
            if record.get("status") in ("已整改", "已办结"):
                return None, f"{segment}整改检查 {record.get('检查编号')} 已完成", []
            record["status"] = "整改中"
            record["pending"] = True
            record["发起整改单位"] = unit
            record["发起整改时间"] = _now()
            seg["发起整改单位"] = unit
            seg["发起整改时间"] = _now()
            messages.append(f"{unit} 已在{segment}发起整改（{record['检查编号']}）")
            records.append(record)
        slip["已启动"] = True
        _refresh_slip(slip)
        return slip_detail(slip), "；".join(messages), records


def continuation_by_check(
    check_number: str, unit: str = "", slip_id: int | str | None = None,
) -> dict[str, Any] | None:
    """按原检查号回看：已完成检查保留原企业和当时管控责任人。"""
    check = find_check(check_number)
    if check is None:
        return None
    candidates = slips_by_check(check_number)
    slip = find_slip(slip_id) if slip_id is not None else (
        candidates[-1] if candidates else None
    )
    enriched_check = dict(check)
    if check.get("status") in COMPLETED_CHECK_STATUSES:
        enriched_check.setdefault("检查时企业名称", check.get("企业名称", ""))
        enriched_check.setdefault("检查时管控责任人", check.get("监管人", ""))
    detail = slip_detail(slip) if slip else None
    operable = detail.get("可办理分段", []) if detail else []
    if detail and unit:
        operable = [
            segment for segment in operable
            if unit in eligible_units(slip, segment)
            and not _current_holder(slip["分段记录"].get(segment, {}))
        ]
    effective = str(slip.get("可发起整改单位") or "") if slip else ""
    return {
        "检查编号": check_number,
        "检查": enriched_check,
        "监管续查联": detail,
        "原企业名称": enriched_check.get("检查时企业名称") or check.get("企业名称", ""),
        "当时管控责任人": enriched_check.get("检查时管控责任人") or check.get("监管人", ""),
        "当前可办理分段": operable,
        "有效责任人": effective,
        "办理资格": detail.get("当前办理资格", {}) if detail else {},
        "分段结算": detail.get("分段结算", {}) if detail else {},
        "移交状态": detail.get("移交状态", "") if detail else "未移交",
    }


class SupervisionSlipService(BaseModuleService):
    MODULE = SLIP_MODULE
    ENTITY = "续查联"
    OPERATION_TERM = "建立续查联"
    LIST_FIELDS = [
        "联编号", "原检查编号", "关联地块", "区县", "排口", "原责任单位",
        "新责任单位", "管控区域", "移交状态", "东段状态", "西段状态",
        "可发起整改单位", "备注说明",
    ]
    REQUIRED_FIELDS = ["原检查编号", "关联地块", "排口", "新责任单位"]
    STATUS_ORDER = ["待交接", "交接中", "东段已核实", "待整改", "已办结"]
    ACTION_RULES = {
        "领取东段": "交接中", "领取西段": "交接中", "领取东西两段": "交接中",
        "提交东段核实": "东段已核实", "采用东段核实": "东段已核实",
        "发起整改": "待整改", "办结续查": "已办结",
    }
    NEGATIVE_ACTIONS = []

    def list_entries(
        self, *, filters: dict[str, str] | None = None, keyword: str | None = None,
        status: str | None = None, page: int = 1, size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        rows = [slip_detail(dict(row)) for row in store.rows(self.MODULE)]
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
                    for field in ("联编号", "原检查编号", "关联地块", "区县", "排口",
                                  "原责任单位", "新责任单位", "旧登记")
                )
            ]
        if status:
            rows = [row for row in rows if row.get("status") == status]
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        slip = store.find(self.MODULE, entry_id)
        return slip_detail(slip) if slip else None

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """续查联登记返回业务拒绝原因；路由通过 create_entry_with_context 区分。"""
        missing = [
            field for field in ("原检查编号", "新责任单位")
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        slip, message, _ = create_handover(values)
        if slip is None:
            return None, [message]
        return slip, []

    def create_entry_with_context(
        self, values: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, list[str], bool]:
        missing = [
            field for field in ("原检查编号", "新责任单位")
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing, True
        slip, message, _ = create_handover(values)
        if slip is None:
            return None, [message], False
        return slip, [], False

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
        slip = find_slip(entry_id)
        if slip is None:
            return None, f"续查联 {entry_id} 不存在或已归档"
        new_unit = str(slip.get("新责任单位") or "")
        old_unit = str(slip.get("原责任单位") or "")
        unit = unit or new_unit
        if action in ("领取东段", "领取西段", "领取东西两段"):
            wanted = {
                "领取东段": [EAST], "领取西段": [WEST], "领取东西两段": [EAST, WEST],
            }[action]
            return claim_segments(entry_id, wanted, unit)
        if action in ("提交东段核实", "现场核实"):
            segment = next((s for s in (segments or [EAST]) if s in SEGMENTS), EAST)
            # 未显式给出办理单位时，按现场页角色：旧页提交东段核实用原责任单位。
            verifier = unit if unit and unit in eligible_units(slip, segment) else old_unit
            return verify_segment(entry_id, segment, verifier, conclusion or "", remark or "")[:2]
        if action == "采用东段核实":
            return adopt_segment(entry_id, EAST, unit)
        if action == "从共同交接再启动":
            return restart_from_handover(entry_id, EAST, unit)
        if action == "发起整改":
            detail = slip_detail(slip)
            wanted = [
                segment for segment in SEGMENTS
                if detail["分段结算"][segment] != "已结算"
                and not detail["分段记录"].get(segment, {}).get("发起整改时间")
                and detail["分段记录"].get(segment, {}).get("核实状态") in VERIFIED_STATUSES
            ]
            if not wanted:
                return None, "没有已核实且未发起整改的分段；请先提交现场核实"
            return initiate_rectification(entry_id, wanted, unit)[:2]
        if action == "结算东段":
            return settle_segment(entry_id, EAST, unit)
        if action == "结算西段":
            return settle_segment(entry_id, WEST, unit)
        if action == "办结续查":
            messages = []
            settled_any = False
            for segment in SEGMENTS:
                seg = _ensure_segment(slip, segment)
                if _segment_is_settled(seg):
                    continue
                if not (
                    _current_holder(seg) or seg.get("核实状态") in VERIFIED_STATUSES
                    or seg.get("采用单位")
                ):
                    continue
                _, message = settle_segment(entry_id, segment, unit)
                messages.append(message)
                settled_any = True
            if not settled_any:
                return None, "东段和西段都没有可结算的办理或核实记录"
            return self.get_entry(entry_id), "；".join(messages)
        return self.run_action(entry_id, action)

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        return self.run_action_with_context(entry_id, action)
