"""数据分析领域服务：L5链终点+L6链终点(栖息地+行为→数据分析)。分析结论汇聚多模块数据。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class DataAnalysisService(BaseModuleService):
    MODULE = "data_analysis"
    ENTITY = "分析记录"
    LIST_FIELDS = ["分析主题", "数据来源", "分析方法", "分析结论", "可视化产出", "分析人", "分析日期", "备注说明"]
    REQUIRED_FIELDS = ["分析主题", "数据来源", "分析方法"]
    STATUS_ORDER = ["待分析", "分析中", "已报告", "待复核"]
    ACTION_RULES = {"开始分析": "分析中", "提交报告": "已报告", "申请复核": "待复核"}
    NEGATIVE_ACTIONS = []

    # 区域比较从原分析实际点提交：这两个动作不走分析状态机，而是触发周度复算域。
    COMPARISON_ACTIONS = {"提交区域比较", "暂缓三区比较"}

    def run_action(self, entry_id: int, action: str, remark: str | None = None):
        if action in self.COMPARISON_ACTIONS:
            return self._run_comparison_action(entry_id, action, remark)
        return super().run_action(entry_id, action, remark)

    def _run_comparison_action(
        self, entry_id: int, action: str, remark: str | None
    ) -> tuple[dict[str, Any] | None, str]:
        analysis = self.get_entry(entry_id)
        if analysis is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"

        # 延迟导入，避免服务注册表初始化顺序带来的循环依赖。
        from app.services import service_for

        package_svc = service_for("weekly_package")
        comparison_svc = service_for("regional_comparison")
        if package_svc is None or comparison_svc is None:
            return analysis, "周度复算服务尚未注册"

        package = package_svc.latest_for_analysis(entry_id)
        if package is None:
            return analysis, "该分析还没有周度分析复算包，请先归集普查批次并办理回交，再提交区域比较"

        if action == "提交区域比较":
            comparison, error = comparison_svc.submit({
                "原分析id": entry_id,
                "package_id": int(package["id"]),
                "mode": "submit",
                "提交人": str(analysis.get("分析人", "") or "研究员"),
            })
            if error:
                return analysis, error
            return analysis, (
                f"已从原分析「{analysis.get('分析主题', '')}」提交区域比较 "
                f"{comparison['比较编号']}：覆盖{comparison['覆盖区域']}，"
                f"合计{comparison['合计数量']}只；{comparison['东区处置']}。"
                f"原输入已快照保存，正式比较不可改写。"
            )

        # 暂缓三区比较：必须带东区待核原因（remark 优先，缺省由引擎按待核准更正生成）。
        comparison, error = comparison_svc.submit({
            "原分析id": entry_id,
            "package_id": int(package["id"]),
            "mode": "postpone",
            "reason": (remark or "").strip() or None,
            "提交人": str(analysis.get("分析人", "") or "研究员"),
        })
        if error:
            return analysis, error
        return analysis, (
            f"已暂缓三区比较（{comparison['比较编号']}）：{comparison['暂缓原因']}"
            f" 可从原回交包 #{package['id']} 续办。"
        )

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        data_source = str(entry.get("数据来源", ""))

        if action == "开始分析":
            if not entry.get("分析日期"):
                return None, "请先填写分析日期"
            # 检查引用的数据源模块是否有数据
            source_modules = data_source.replace("+", " ").replace("_", " ").split(" ")
            source_keys = [s.strip() for s in source_modules if s.strip() and not s.strip().isdigit()]
            for sk in source_keys:
                if sk in store.module_names():
                    src_rows = store.rows(sk)
                    if len(src_rows) < 3:
                        return None, f"数据源「{sk}」仅有{len(src_rows)}条数据，不满足最小分析样本量(3)"

        if action == "提交报告":
            if not str(entry.get("分析结论", "")).strip():
                return None, "请先填写分析结论"
            if not str(entry.get("可视化产出", "")).strip():
                return None, "请先产出可视化结果"

        entry["status"] = target
        entry["pending"] = target not in ("已报告", "待复核")
        entry["abnormal"] = False
        return entry, f"{self.ENTITY}已{action}"

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if not str(values.get(f, "")).strip()]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []