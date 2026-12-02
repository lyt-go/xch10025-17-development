"""种群普查勘误/更正领域服务。

业务规则（周度区域比较场景）：
- 普查员只能在某条「原确认」普查单上登记更正单，填写更正范围与有效时间；
- 更正单有独立状态流转：待核准 → 已核准 / 已驳回；
- 更正全程只追加、不改写原普查单：原确认的目击数量永远保留；
- 只有「已核准」且对所选统计周有效的更正才会替代原读数成为当期输入；
  尚未核准的 9 只更正不得参与当期合计。
"""
from __future__ import annotations

import datetime as _dt
import re
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

CORRECTION_MODULE = "census_correction"


def now_str() -> str:
    return _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def current_week() -> str:
    today = _dt.date.today()
    y, w, _ = today.isocalendar()
    return f"{y}-W{w:02d}"


def to_count(value: Any, default: int = 0) -> int:
    """把「8」「9只」之类的读数安全转成整数。"""
    if value is None or value == "":
        return default
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    match = re.search(r"-?\d+", str(value).replace(",", ""))
    return int(match.group(0)) if match else default


def normalize_week(value: Any) -> str | None:
    """把各种周次/日期写法归一为 ``YYYY-Www``；无法识别时原样返回去空格字符串。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text in ("本周", "当期", "本期", "这周", "本周内"):
        return current_week()
    # 纯日期（可能带时间）：2026-12-02 / 2026/12/02
    date_match = re.match(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", text)
    if date_match:
        year, month, day = (int(g) for g in date_match.groups())
        try:
            iso_year, iso_week, _ = _dt.date(year, month, day).isocalendar()
            return f"{iso_year}-W{iso_week:02d}"
        except ValueError:
            return text
    # 2026年第49周 / 2026 年 49 周
    cn_match = re.search(r"(\d{4})\s*年\s*第?\s*(\d{1,2})\s*周", text)
    if cn_match:
        year, week = int(cn_match.group(1)), int(cn_match.group(2))
        if 1 <= week <= 53:
            return f"{year}-W{week:02d}"
    # 2026-W49 / 2026w49 / 2026_W49
    week_match = re.search(r"(\d{4})\s*[-_/]?\s*[Ww]?\s*(\d{1,2})(?!\d)", text)
    if week_match:
        year, week = int(week_match.group(1)), int(week_match.group(2))
        if 1 <= week <= 53:
            return f"{year}-W{week:02d}"
    return text


def week_applies(effective_time: Any, week: str | None) -> bool:
    """更正的有效时间是否覆盖所选统计周。

    有效时间留空或写「本周/当期」视为对任意当期适用；
    有明确周次/日期时按 ISO 周归一后比较；未指定统计周时不做周期限制。
    """
    if week is None:
        return True
    raw = str(effective_time or "").strip()
    if not raw or raw in ("本周", "当期", "本期", "这周"):
        return True
    return normalize_week(raw) == normalize_week(week)


def corrections_for_census(census_id: int) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in store.rows(CORRECTION_MODULE)
        if int(row.get("关联普查单id", 0) or 0) == int(census_id)
    ]


def resolve_batch_reading(
    census: dict[str, Any],
    corrections: list[dict[str, Any]] | None = None,
    week: str | None = None,
) -> dict[str, Any]:
    """解析一个实际普查批次在某统计周的当期有效读数与采用版本。

    原确认读数始终来自普查单本身（不被更正改写）；
    仅已核准且有效时间覆盖本周的更正可作为替代读数。
    """
    census_id = int(census["id"])
    if corrections is None:
        corrections = corrections_for_census(census_id)
    original_count = to_count(census.get("目击数量"), 0)

    approved = [
        c for c in corrections
        if c.get("status") == "已核准" and week_applies(c.get("有效时间"), week)
    ]
    pending = [c for c in corrections if c.get("status") == "待核准"]
    rejected = [c for c in corrections if c.get("status") == "已驳回"]

    chosen = None
    if approved:
        # 同一原单存在多条获准更正时，以真正批准时间最晚（并列取 id 最大）的为准。
        chosen = max(
            approved,
            key=lambda c: (str(c.get("核准时间", "") or ""), int(c.get("id", 0))),
        )

    if chosen is not None:
        adopted_count = to_count(chosen.get("更正读数"), original_count)
        version = "已核准更正"
    else:
        adopted_count = original_count
        version = "原确认"

    def brief(c: dict[str, Any], *, for_week: bool | None = None) -> dict[str, Any]:
        item = {
            "id": c.get("id"),
            "更正范围": c.get("更正范围", ""),
            "原读数": c.get("原读数"),
            "更正读数": c.get("更正读数"),
            "有效时间": c.get("有效时间", ""),
            "状态": c.get("status", ""),
            "登记人": c.get("登记人", ""),
            "登记时间": c.get("登记时间", ""),
            "核准人": c.get("核准人", ""),
            "核准时间": c.get("核准时间", ""),
        }
        if for_week is not None:
            item["对本周有效"] = for_week
        return item

    return {
        "census_id": census_id,
        "区域": str(census.get("普查区域", "")),
        "目标物种": str(census.get("目标物种", "")),
        "调查方法": str(census.get("调查方法", "")),
        "普查人": str(census.get("普查人", "")),
        "普查日期": str(census.get("普查日期", "")),
        "普查状态": str(census.get("status", "")),
        "原确认读数": original_count,
        "采用读数": adopted_count,
        "采用版本": version,
        "更正单id": chosen.get("id") if chosen else None,
        "更正读数": to_count(chosen.get("更正读数")) if chosen else None,
        "更正范围": chosen.get("更正范围", "") if chosen else "",
        "有效时间": chosen.get("有效时间", "") if chosen else "",
        "核准人": chosen.get("核准人", "") if chosen else "",
        "核准时间": chosen.get("核准时间", "") if chosen else "",
        "登记时间": chosen.get("登记时间", "") if chosen else "",
        "待核准更正": [
            brief(c, for_week=week_applies(c.get("有效时间"), week)) for c in pending
        ],
        "已驳回更正": [brief(c) for c in rejected],
        "全部更正": [brief(c) for c in sorted(corrections, key=lambda c: int(c.get("id", 0)))],
    }


class CensusCorrectionService(BaseModuleService):
    MODULE = CORRECTION_MODULE
    ENTITY = "普查更正单"
    LIST_FIELDS = [
        "关联普查单id", "普查区域", "目标物种", "统计周",
        "更正范围", "原读数", "更正读数", "有效时间", "更正原因",
        "登记人", "登记时间", "状态",
        "审核人", "审核时间", "核准人", "核准时间", "核准备注",
    ]
    REQUIRED_FIELDS = ["关联普查单id", "更正范围", "更正读数", "有效时间"]
    STATUS_ORDER = ["待核准", "已核准", "已驳回"]
    ACTION_RULES = {"核准": "已核准", "驳回": "已驳回"}
    NEGATIVE_ACTIONS = ["驳回"]

    def __init__(self) -> None:
        # 工作流集合不在 SEED_ROWS 中，启动时确保 SQLite 内有对应存储行。
        store.ensure_collection(self.MODULE)

    # ── 登记更正 ──────────────────────────────────────────────
    def _build_entry(self, values: dict[str, Any], rows: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, list[str]]:
        errors: list[str] = []
        raw_census_id = values.get("关联普查单id")
        try:
            census_id = int(raw_census_id)
        except (TypeError, ValueError):
            return None, ["关联普查单id 必须是原普查确认单编号"]
        census = store.find("population_census", census_id)
        if census is None:
            return None, [f"原普查确认单 #{census_id} 不存在，无法登记更正"]

        scope = str(values.get("更正范围", "") or "").strip()
        effective = str(values.get("有效时间", "") or "").strip()
        if not scope:
            errors.append("更正范围不能为空（需写明更正的区域/周次/读数范围）")
        if not effective:
            errors.append("有效时间不能为空（需写明更正对哪一周/哪一天起有效）")
        new_count = to_count(values.get("更正读数"), default=-1)
        if new_count < 0:
            errors.append("更正读数必须是不小于 0 的数量")
        if errors:
            return None, errors

        original_count = to_count(census.get("目击数量"), 0)
        try:
            seq = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        except (TypeError, ValueError):
            seq = len(rows) + 1

        entry: dict[str, Any] = {
            "id": seq,
            "关联普查单id": census_id,
            "普查区域": str(census.get("普查区域", "")),
            "目标物种": str(census.get("目标物种", "")),
            "统计周": str(values.get("统计周", "") or normalize_week(effective) or current_week()),
            "更正范围": scope,
            "原读数": to_count(values.get("原读数"), original_count),
            "更正读数": new_count,
            "有效时间": effective,
            "更正原因": str(values.get("更正原因", "") or values.get("remark", "") or ""),
            "登记人": str(values.get("登记人", "") or "东区普查员"),
            "登记时间": str(values.get("登记时间", "") or now_str()),
            "状态": "待核准",
            "审核人": "",
            "审核时间": "",
            "核准人": "",
            "核准时间": "",
            "核准备注": "",
            "status": "待核准",
            "pending": True,
            "abnormal": False,
        }
        return entry, []

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        rows = store.rows(self.MODULE)
        entry, errors = self._build_entry(values, rows)
        if entry is None:
            return None, errors
        rows.append(entry)
        return entry, []

    def register_correction(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        """供专用路由调用：在一个事务内登记并返回可读错误信息。"""
        with store.edit(self.MODULE):
            entry, errors = self._create_entry(values)
            if entry is None:
                return None, "；".join(errors)
            return entry, None

    # ── 核准 / 驳回 ───────────────────────────────────────────
    @staticmethod
    def _apply_review(
        entry: dict[str, Any],
        approve: bool,
        operator: str | None = None,
        reviewed_at: str | None = None,
        note: str | None = None,
    ) -> None:
        stamp = str(reviewed_at or now_str())
        reviewer = str(operator or entry.get("核准人") or "").strip() or "审核负责人"
        new_status = "已核准" if approve else "已驳回"
        entry["status"] = new_status
        entry["状态"] = new_status
        entry["pending"] = False
        entry["abnormal"] = not approve
        entry["审核人"] = reviewer
        entry["审核时间"] = stamp
        if approve:
            # 「真正何时批准」以核准时间为准，单独保留，便于追溯替代读数生效点。
            entry["核准人"] = reviewer
            entry["核准时间"] = stamp
        if note:
            entry["核准备注"] = note

    def review_correction(
        self,
        correction_id: int,
        approve: bool,
        operator: str | None = None,
        reviewed_at: str | None = None,
        note: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, correction_id)
            if entry is None:
                return None, f"更正单 {correction_id} 不存在"
            if entry.get("status") != "待核准":
                return None, f"更正单 #{correction_id} 当前状态为「{entry.get('status')}」，仅待核准更正可以审核"
            self._apply_review(entry, approve, operator, reviewed_at, note)
            action_text = "核准" if approve else "驳回"
            return entry, f"更正单 #{correction_id}（{entry.get('更正范围', '')}）已{action_text}"

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if entry.get("status") != "待核准":
            return None, f"更正单 #{entry_id} 当前状态为「{entry.get('status')}」，不能重复审核"
        remark = self.action_remark()
        approve = action == "核准"
        self._apply_review(entry, approve, note=remark)
        return entry, f"更正单 #{entry_id} 已{action}"

    # ── 查询辅助 ──────────────────────────────────────────────
    def trace_for_census(self, census_id: int, week: str | None = None) -> dict[str, Any]:
        census = store.find("population_census", census_id)
        if census is None:
            return {"census_id": census_id, "found": False}
        corrections = corrections_for_census(census_id)
        return {
            "found": True,
            "week": week or normalize_week(census.get("普查日期")) or current_week(),
            "census": census,
            "original": {
                "普查单id": census["id"],
                "普查区域": census.get("普查区域", ""),
                "目击数量": to_count(census.get("目击数量"), 0),
                "状态": census.get("status", ""),
                "普查日期": census.get("普查日期", ""),
            },
            "corrections": corrections,
            "effective": resolve_batch_reading(census, corrections, week),
        }

    def trace_region(self, region: str, week: str | None = None) -> dict[str, Any]:
        week_label = week or current_week()
        confirmations = [
            row for row in store.rows("population_census")
            if str(row.get("普查区域", "")).strip() == str(region).strip()
        ]
        items = [self.trace_for_census(int(row["id"]), week_label) for row in confirmations]
        return {
            "region": region,
            "week": week_label,
            "total_confirmations": len(items),
            "confirmations": items,
        }
