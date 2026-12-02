"""种群普查领域服务：L2链终点+L5链中间节点(栖息地→种群普查→数据分析)。
跨模块约束：普查区域→habitat_survey(调查区域)，目标物种→species_register(物种名称)。
"""
from __future__ import annotations

import datetime as _dt
from typing import Any

from app.services.base import BaseModuleService
from app.services.census_correction import current_week, normalize_week, now_str, to_count
from app.store import store


class PopulationCensusService(BaseModuleService):
    MODULE = "population_census"
    ENTITY = "普查记录"
    LIST_FIELDS = ["普查区域", "目标物种", "调查方法", "目击数量", "置信区间", "普查人", "普查日期", "备注说明"]
    REQUIRED_FIELDS = ["普查区域", "目标物种", "调查方法"]
    STATUS_ORDER = ["待普查", "已普查", "已确认", "需重查"]
    ACTION_RULES = {"执行普查": "已普查", "确认结果": "已确认", "申请重查": "需重查"}
    NEGATIVE_ACTIONS = ["申请重查"]

    CROSS_VALIDATE = {
        "普查区域": ("habitat_survey", "调查区域", None),
        "目标物种": ("species_register", "物种名称", None),
    }

    ACTION_HOLD = {
        "action": "确认结果",
        "source": "genetic_sample",
        "match_field": "备注说明",
        "source_status": "待采集",
        "message": "该种群普查依赖遗传样本支持，请完成相关遗传样本采集后再确认普查结果",
    }

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        region = str(entry.get("普查区域", ""))
        species_name = str(entry.get("目标物种", ""))

        if action == "执行普查":
            if not entry.get("普查日期"):
                return None, "请先填写普查日期"
            # 检查对应栖息地调查是否完成
            habitat_rows = self.find_module_entities("habitat_survey", "调查区域", region)
            if habitat_rows and habitat_rows[0].get("status") == "待调查":
                return None, f"普查区域「{region}」的栖息地调查尚未开始，请先完成栖息地调查"

        if action == "确认结果":
            if int(str(entry.get("目击数量", "0"))) == 0:
                return None, "目击数量为0，请先执行普查并填写目击数量"
            if str(entry.get("置信区间", "")) == "—":
                return None, "请填写置信区间后再确认普查结果"

            # 种群数量趋势对比
            species_rows = self.find_module_entities("species_register", "物种名称", species_name)
            total_count = int(str(entry.get("目击数量", "0")))
            if species_rows:
                registered_pop = str(species_rows[0].get("种群数量", ""))
                if "约" not in registered_pop and registered_pop.isdigit():
                    reg_count = int(registered_pop)
                    if total_count < reg_count * 0.5:
                        entry["abnormal"] = True

        if action == "申请重查":
            if not str(entry.get("备注说明", "")).strip():
                return None, "申请重查时请填写重查原因到备注字段"
            entry["abnormal"] = True

        entry["status"] = target
        entry["pending"] = target not in ("已确认", "需重查")
        return entry, f"{self.ENTITY}已{action}"

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if not str(values.get(f, "")).strip()]
        if missing:
            return None, missing
        validation_errors = self._run_cross_validation(values)
        if validation_errors:
            return None, validation_errors
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    def register_weekly_batch(
        self, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str | None]:
        """登记一个周度区域普查批次（如北区18只、东区补报8只）并直接形成「已确认」确认单。

        周度区域批次是面向周度比较的汇总计数，区域名（北区/南区/东区）不对应
        栖息地调查台账，因此不走 habitat_survey/species_register 的跨模块强校验；
        记录仍完整落在种群普查模块，普查员可在原确认单上登记更正。
        """
        region = str(values.get("区域") or values.get("普查区域") or "").strip()
        if not region:
            return None, "缺少普查区域（如 北区/南区/东区）"
        count = to_count(values.get("数量") if values.get("数量") is not None else values.get("目击数量"), -1)
        if count < 0:
            return None, "缺少有效的目击数量（只）"
        week = normalize_week(values.get("统计周") or values.get("week")) or current_week()
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
            note = str(
                values.get("备注") or values.get("备注说明")
                or f"周度复算批次｜统计周{week}｜{region}区域数量汇总"
            )
            entry: dict[str, Any] = {
                "id": entry_id,
                "普查区域": region,
                "目标物种": str(values.get("物种") or values.get("目标物种") or "区域种群周度普查"),
                "调查方法": str(values.get("调查方法") or "周度同步调查计数"),
                "目击数量": count,
                "置信区间": str(values.get("置信区间") or "95%"),
                "普查人": str(values.get("普查人") or "周度普查员"),
                "普查日期": str(values.get("普查日期") or _dt.date.today().isoformat()),
                "备注说明": note,
                "统计周": week,
                "周度批次": True,
                "批次登记时间": now_str(),
                "status": "已确认",
                "pending": False,
                "abnormal": False,
            }
            rows.append(entry)
            return entry, None