"""周度分析复算包与区域比较领域服务。

链路（对应本期周度三区比较场景）：

    种群普查确认批次（北区18 / 南区12 / 东区原确认8）
        → 周度分析复算包（按实际批次归集，办理回交并出具复算见证）
        → 区域比较（从原数据分析记录的实际点提交）

硬规则：
1. 每个实际普查批次只计入一次（按普查单 id 去重；更正只是同一批次的版本替换）；
2. 当期输入只采用「原确认」或「已核准且对本周有效」的更正读数，待核准更正不生效；
3. 覆盖范围由实际批次推导，只有北/南批次时绝不能自称覆盖三区；
4. 已正式发出的区域比较冻结输入快照，事后东区更正获批也不改写旧比较
   （38 只的比较永远保存当时的 8 只原输入；此前两区 30 只比较保持 30）。
"""
from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
from typing import Any

from app.services.base import BaseModuleService
from app.services.census_correction import (
    current_week,
    corrections_for_census,
    normalize_week,
    now_str,
    resolve_batch_reading,
    to_count,
)
from app.store import store

PACKAGE_MODULE = "weekly_package"
COMPARISON_MODULE = "regional_comparison"


# ── 纯计算引擎 ──────────────────────────────────────────────────────────────

def canonical_fingerprint(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def build_batch_snapshot(census_id: int, week: str | None) -> dict[str, Any]:
    census = store.find("population_census", census_id)
    if census is None:
        raise KeyError(census_id)
    corrections = corrections_for_census(census_id)
    return resolve_batch_reading(census, corrections, week)


def dedupe_snapshots(snapshots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同一实际批次（同一张普查确认单）只保留一条，杜绝重复计入。"""
    seen: set[int] = set()
    result: list[dict[str, Any]] = []
    for snap in snapshots:
        cid = int(snap["census_id"])
        if cid in seen:
            continue
        seen.add(cid)
        result.append(snap)
    return result


def summarize(snapshots: list[dict[str, Any]]) -> dict[str, Any]:
    region_totals: dict[str, int] = {}
    order: list[str] = []
    for snap in snapshots:
        region = str(snap.get("区域") or "未分区")
        if region not in region_totals:
            region_totals[region] = 0
            order.append(region)
        region_totals[region] += int(snap.get("采用读数", 0))
    return {
        "regions": order,
        "region_totals": {r: region_totals[r] for r in order},
        "total": sum(region_totals.values()),
        "batch_count": len(snapshots),
    }


def format_region_totals(summary: dict[str, Any]) -> str:
    return "、".join(f"{region}{count}只" for region, count in summary["region_totals"].items())


def compose_east_handling(snapshots: list[dict[str, Any]]) -> str:
    """生成东区处置说明：明确当期用的是原确认还是后来获准的更正。"""
    east = [s for s in snapshots if "东" in str(s.get("区域", ""))]
    if not east:
        regions = "、".join(str(s.get("区域")) for s in snapshots) or "无"
        return f"本次未纳入东区批次，实际仅覆盖{regions}"
    parts: list[str] = []
    for s in east:
        cid = s["census_id"]
        if s["采用版本"] == "已核准更正":
            parts.append(
                f"东区普查单#{cid}采用后来获准的更正读数{s['采用读数']}只"
                f"（更正单#{s['更正单id']}，真正核准时间{s['核准时间'] or '未知'}；"
                f"原确认{s['原确认读数']}只保留未擦除）"
            )
        else:
            pending = s.get("待核准更正") or []
            week_pending = [p for p in pending if p.get("对本周有效", True)]
            if week_pending:
                p = week_pending[0]
                parts.append(
                    f"东区普查单#{cid}当期采用仍有效的原确认读数{s['原确认读数']}只；"
                    f"更正单#{p['id']}申请改为{p['更正读数']}只（有效时间{p.get('有效时间','')}）"
                    f"尚在核准中，按规则未替换原读数"
                )
            elif pending:
                p = pending[0]
                parts.append(
                    f"东区普查单#{cid}采用原确认读数{s['原确认读数']}只；"
                    f"另有更正单#{p['id']}（{p['更正读数']}只）待核准且不在本周有效范围"
                )
            else:
                parts.append(f"东区普查单#{cid}采用原确认读数{s['原确认读数']}只（无更正）")
    return "；".join(parts)


def compose_conclusion(week: str, snapshots: list[dict[str, Any]], summary: dict[str, Any]) -> str:
    coverage = "、".join(summary["regions"])
    lines = [
        f"统计周{week}周度复算：共归集{summary['batch_count']}个实际普查批次"
        f"（每个批次仅计一次），覆盖{coverage}，区域合计{format_region_totals(summary)}，"
        f"三区/多区合计{summary['total']}只。"
    ]
    lines.append(compose_east_handling(snapshots))
    if set(summary["regions"]) >= {"北区", "南区", "东区"}:
        lines.append("北、南、东三区批次齐备，已形成可提交的三区区域比较。")
    elif {"北区", "南区"} <= set(summary["regions"]):
        lines.append("当前仅北、南原包批次，结果只覆盖两区（合计%d只），不能自称覆盖三区。" % summary["total"])
    else:
        lines.append("当前覆盖范围不足，尚不构成完整区域比较。")
    return "".join(lines)


def make_witness(package_id: int, week: str, snapshots: list[dict[str, Any]],
                 summary: dict[str, Any], operator: str) -> dict[str, Any]:
    compact_week = week.replace("-", "").replace("W", "")
    seq = 1
    witness_id = f"WIT-{compact_week}-P{package_id:03d}-{seq:02d}"
    fingerprint_payload = [
        {
            "census_id": s["census_id"],
            "区域": s["区域"],
            "采用版本": s["采用版本"],
            "采用读数": s["采用读数"],
            "更正单id": s["更正单id"],
            "核准时间": s["核准时间"],
        }
        for s in snapshots
    ]
    return {
        "编号": witness_id,
        "时间": now_str(),
        "办理人": operator or "数据分析师",
        "统计周": week,
        "输入指纹": canonical_fingerprint(fingerprint_payload),
        "批次见证": fingerprint_payload,
        "区域合计": summary["region_totals"],
        "合计数量": summary["total"],
        "结论": compose_conclusion(week, snapshots, summary),
    }


# ── 周度分析复算包 ──────────────────────────────────────────────────────────

class WeeklyPackageService(BaseModuleService):
    MODULE = PACKAGE_MODULE
    ENTITY = "周度分析复算包"
    LIST_FIELDS = [
        "包编号", "统计周", "原分析id", "原分析主题", "办理人", "包状态",
        "覆盖区域", "区域合计", "合计数量", "可提交比较", "复算结论",
        "复算见证编号", "回交时间", "备注说明",
    ]
    REQUIRED_FIELDS = ["统计周"]
    STATUS_ORDER = ["待回交", "回交中", "已回交"]
    ACTION_RULES = {"办理回交": "已回交", "重新复算": "已回交"}

    def __init__(self) -> None:
        store.ensure_collection(self.MODULE)

    @staticmethod
    def _refs_from_values(values: dict[str, Any]) -> list[int]:
        raw_refs: list[Any] = []
        if isinstance(values.get("census_ids"), list):
            raw_refs.extend(values["census_ids"])
        if isinstance(values.get("普查单ids"), list):
            raw_refs.extend(values["普查单ids"])
        if isinstance(values.get("batches"), list):
            for item in values["batches"]:
                if isinstance(item, dict):
                    raw_refs.append(item.get("census_id") or item.get("普查单id"))
                else:
                    raw_refs.append(item)
        refs: list[int] = []
        for raw in raw_refs:
            try:
                cid = int(raw)
            except (TypeError, ValueError):
                continue
            if cid not in refs:
                refs.append(cid)
        return refs

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        rows = store.rows(self.MODULE)
        week = normalize_week(values.get("统计周") or values.get("week")) or current_week()

        analysis_id: int | None = None
        analysis_topic = str(values.get("原分析主题", "") or "")
        if values.get("原分析id") not in (None, ""):
            try:
                analysis_id = int(values["原分析id"])
            except (TypeError, ValueError):
                return None, ["原分析id 必须是数据分析记录编号"]
            analysis = store.find("data_analysis", analysis_id)
            if analysis is None:
                return None, [f"原分析记录 #{analysis_id} 不存在，复算包必须挂在原分析实际点上"]
            analysis_topic = analysis_topic or str(analysis.get("分析主题", ""))

        refs = self._refs_from_values(values)
        missing = [cid for cid in refs if store.find("population_census", cid) is None]
        if missing:
            return None, [f"普查批次单 #{', #'.join(map(str, missing))} 不存在"]

        seq = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        package_id = seq
        code = str(values.get("包编号", "") or "").strip() or (
            f"PKG-{week.replace('-', '').replace('W', '')}-{package_id:03d}"
        )
        operator = str(values.get("办理人", "") or "数据分析师")

        entry: dict[str, Any] = {
            "id": package_id,
            "包编号": code,
            "统计周": week,
            "原分析id": analysis_id,
            "原分析主题": analysis_topic,
            "办理人": operator,
            "包状态": "待回交",
            "覆盖区域": "",
            "区域合计": "",
            "合计数量": 0,
            "可提交比较": False,
            "复算结论": "",
            "复算见证编号": "",
            "回交时间": "",
            "备注说明": str(values.get("备注说明", "") or values.get("remark", "") or ""),
            # 工作流内部结构
            "batch_refs": refs,
            "adopted_batches": [],
            "witnesses": [],
            "region_totals": {},
            "status": "待回交",
            "pending": True,
            "abnormal": False,
        }
        rows.append(entry)
        return entry, []

    def create_package(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        with store.edit(self.MODULE):
            entry, errors = self._create_entry(values)
            if entry is None:
                return None, "；".join(errors)
            return entry, None

    def list_for_analysis(self, analysis_id: int) -> list[dict[str, Any]]:
        return [
            row for row in store.rows(self.MODULE)
            if int(row.get("原分析id") or 0) == int(analysis_id)
        ]

    def latest_for_analysis(self, analysis_id: int) -> dict[str, Any] | None:
        packages = self.list_for_analysis(analysis_id)
        return max(packages, key=lambda r: int(r.get("id", 0)), default=None)

    def _handback_locked(
        self, package: dict[str, Any], operator: str | None = None
    ) -> tuple[dict[str, Any] | None, str | None]:
        refs = list(package.get("batch_refs") or [])
        if not refs:
            return None, "复算包尚未纳入任何普查批次，无法办理回交"
        week = str(package.get("统计周") or current_week())
        snapshots: list[dict[str, Any]] = []
        for cid in refs:
            census = store.find("population_census", int(cid))
            if census is None:
                return None, f"普查批次单 #{cid} 已不存在，无法复算"
            snapshots.append(build_batch_snapshot(int(cid), week))
        snapshots = dedupe_snapshots(snapshots)
        summary = summarize(snapshots)
        person = str(operator or package.get("办理人") or "数据分析师")
        witness = make_witness(int(package["id"]), week, snapshots, summary, person)

        witnesses = list(package.get("witnesses") or [])
        # 见证编号按本次回交次序生成，保证同包多次复算的见证不互相覆盖。
        witness["编号"] = f"WIT-{week.replace('-', '').replace('W', '')}-P{int(package['id']):03d}-{len(witnesses) + 1:02d}"
        witnesses.append(witness)

        package["witnesses"] = witnesses
        package["adopted_batches"] = snapshots
        package["region_totals"] = summary["region_totals"]
        package["覆盖区域"] = "、".join(summary["regions"])
        package["区域合计"] = format_region_totals(summary)
        package["合计数量"] = summary["total"]
        package["复算结论"] = witness["结论"]
        package["复算见证编号"] = witness["编号"]
        package["可提交比较"] = True
        package["包状态"] = "已回交"
        package["status"] = "已回交"
        package["pending"] = False
        package["abnormal"] = False
        package["回交时间"] = now_str()
        package["办理人"] = person
        return package, None

    def handback(
        self, package_id: int, operator: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            package = store.find(self.MODULE, package_id)
            if package is None:
                return None, f"周度复算包 {package_id} 不存在"
            entry, error = self._handback_locked(package, operator)
            if error:
                return None, error
            assert entry is not None
            return entry, (
                f"复算包「{entry['包编号']}」已办理回交并出具本期复算见证 "
                f"{entry['复算见证编号']}：{entry['覆盖区域']}合计{entry['合计数量']}只"
            )

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        package = self.get_entry(entry_id)
        if package is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        entry, error = self._handback_locked(package)
        if error:
            return None, error
        assert entry is not None
        return entry, (
            f"周度复算包已{action}，复算见证 {entry['复算见证编号']}："
            f"{entry['覆盖区域']}合计{entry['合计数量']}只"
        )

    def adopted_batches_csv(self, package_id: int) -> tuple[str, str] | None:
        package = self.get_entry(package_id)
        if package is None:
            return None
        snapshots = package.get("adopted_batches") or []
        week = str(package.get("统计周", ""))
        output = io.StringIO()
        output.write("﻿")
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow([
            "批次序号", "统计周", "区域", "目标物种", "普查单id", "普查状态",
            "原确认读数", "采用版本", "采用读数", "更正单id", "更正读数",
            "更正范围", "有效时间", "核准人", "核准时间",
            "待核准更正(未采用)", "回交包编号", "复算见证编号",
        ])

        def guard(value: Any) -> Any:
            text = str(value if value is not None else "")
            return "'" + text if text.startswith(("=", "+", "-", "@")) else text

        for index, s in enumerate(snapshots, start=1):
            pending = s.get("待核准更正") or []
            pending_text = "；".join(
                f"#{p.get('id')}→{p.get('更正读数')}只({p.get('状态')})" for p in pending
            )
            writer.writerow([
                guard(index), guard(week), guard(s.get("区域", "")), guard(s.get("目标物种", "")),
                guard(s.get("census_id")), guard(s.get("普查状态", "")),
                guard(s.get("原确认读数")), guard(s.get("采用版本")), guard(s.get("采用读数")),
                guard(s.get("更正单id") if s.get("更正单id") is not None else ""),
                guard(s.get("更正读数") if s.get("更正读数") is not None else ""),
                guard(s.get("更正范围", "")), guard(s.get("有效时间", "")),
                guard(s.get("核准人", "")), guard(s.get("核准时间", "")),
                guard(pending_text), guard(package.get("包编号", "")),
                guard(package.get("复算见证编号", "")),
            ])
        filename = f"adopted-census-batches-{package.get('包编号', package_id)}.csv"
        return output.getvalue(), filename


# ── 区域比较（正式发出后不可变） ────────────────────────────────────────────

class RegionalComparisonService(BaseModuleService):
    MODULE = COMPARISON_MODULE
    ENTITY = "区域比较"
    LIST_FIELDS = [
        "比较编号", "统计周", "原分析id", "原分析主题", "覆盖区域", "区域合计",
        "合计数量", "东区处置", "提交人", "提交时间", "状态", "来源回交包id",
        "复算见证编号", "暂缓原因", "续办入口", "备注说明",
    ]
    STATUS_ORDER = ["已暂缓", "已发出"]
    ACTION_RULES = {}  # 正式比较只允许创建/查询，不提供状态改写动作

    def __init__(self) -> None:
        store.ensure_collection(self.MODULE)

    def list_for_analysis(self, analysis_id: int) -> list[dict[str, Any]]:
        return [
            row for row in store.rows(self.MODULE)
            if int(row.get("原分析id") or 0) == int(analysis_id)
        ]

    def list_all(self) -> list[dict[str, Any]]:
        return list(store.rows(self.MODULE))

    def _resolve_inputs(
        self, values: dict[str, Any]
    ) -> tuple[str | None, dict[str, Any] | None, list[int] | None, str | None]:
        """返回 (错误, package, refs, week)。"""
        week = normalize_week(values.get("统计周") or values.get("week"))
        package = None
        pid = values.get("package_id") or values.get("回交包id")
        if pid not in (None, ""):
            try:
                package = store.find(PACKAGE_MODULE, int(pid))
            except (TypeError, ValueError):
                return f"回交包编号无效：{pid}", None, None, week
            if package is None:
                return f"周度复算包 #{pid} 不存在", None, None, week
        refs = WeeklyPackageService._refs_from_values(values)
        if not refs and package is not None:
            refs = [int(cid) for cid in (package.get("batch_refs") or [])]
        if not refs:
            return "提交区域比较需要指定回交包或普查批次（census_ids）", package, None, week
        missing = [cid for cid in refs if store.find("population_census", cid) is None]
        if missing:
            return f"普查批次单 #{', #'.join(map(str, missing))} 不存在", package, refs, week
        if week is None and package is not None:
            week = str(package.get("统计周") or current_week())
        if week is None:
            week = current_week()
        return None, package, refs, week

    def submit(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        with store.edit(self.MODULE):
            try:
                analysis_id = int(values.get("原分析id") or values.get("analysis_id"))
            except (TypeError, ValueError):
                return None, "缺少原分析记录编号（区域比较必须从原分析实际点提交）"
            analysis = store.find("data_analysis", analysis_id)
            if analysis is None:
                return None, f"原分析记录 #{analysis_id} 不存在"

            error, package, refs, week = self._resolve_inputs(values)
            if error:
                return None, error
            assert refs is not None and week is not None

            snapshots = dedupe_snapshots(
                [build_batch_snapshot(cid, week) for cid in refs]
            )
            summary = summarize(snapshots)
            east_note = compose_east_handling(snapshots)
            mode = str(values.get("mode", "submit") or "submit").strip()
            operator = str(values.get("提交人", "") or values.get("operator", "") or "研究员")

            rows = store.rows(self.MODULE)
            seq = max((int(row.get("id", 0)) for row in rows), default=0) + 1
            compact_week = week.replace("-", "").replace("W", "")
            code = f"CMP-{compact_week}-{seq:03d}"
            resume_route = f"/data_analysis?focus={analysis_id}" + (
                f"&package={int(package['id'])}" if package is not None else ""
            )

            if mode == "postpone":
                reason = str(values.get("reason", "") or values.get("暂缓原因", "") or "").strip()
                if not reason:
                    pending_east = [
                        p for s in snapshots if "东" in str(s.get("区域", ""))
                        for p in (s.get("待核准更正") or [])
                        if p.get("对本周有效", True)
                    ]
                    if pending_east:
                        p = pending_east[0]
                        reason = (
                            f"东区更正单#{p['id']}申请将读数改为{p['更正读数']}只"
                            f"（有效时间{p.get('有效时间','')}）尚未核准受理完成，"
                            f"当期仅有原确认读数可用；按负责人安排暂缓本次三区比较，"
                            f"待东区复核核准后从原回交包续办。"
                        )
                    else:
                        reason = "东区复核尚未完成，暂缓本次三区比较，待东区读数确认后从原回交包续办。"
                entry: dict[str, Any] = {
                    "id": seq,
                    "比较编号": code,
                    "统计周": week,
                    "原分析id": analysis_id,
                    "原分析主题": str(analysis.get("分析主题", "")),
                    "覆盖区域": "、".join(summary["regions"]),
                    "区域合计": format_region_totals(summary),
                    "合计数量": summary["total"],
                    "东区处置": east_note,
                    "提交人": operator,
                    "提交时间": now_str(),
                    "状态": "已暂缓",
                    "status": "已暂缓",
                    "来源回交包id": int(package["id"]) if package is not None else "",
                    "复算见证编号": str(package.get("复算见证编号", "")) if package else "",
                    "暂缓原因": reason,
                    "续办入口": resume_route,
                    "备注说明": str(values.get("备注说明", "") or ""),
                    "mode": "postpone",
                    "region_totals": summary["region_totals"],
                    "coverage_regions": summary["regions"],
                    "input_snapshot": copy.deepcopy(snapshots),
                    "resume": {
                        "route": resume_route,
                        "package_id": int(package["id"]) if package is not None else None,
                        "label": "从原回交续办",
                    },
                    "status_field": "已暂缓",
                    "pending": True,
                    "abnormal": False,
                }
                rows.append(entry)
                return entry, None

            # ── 正式发出：冻结当时真实采用的全部输入 ──
            frozen_inputs: list[dict[str, Any]] = []
            for snap in snapshots:
                cid = int(snap["census_id"])
                frozen_inputs.append({
                    "batch_snapshot": copy.deepcopy(snap),
                    "普查单原件": copy.deepcopy(store.find("population_census", cid)),
                    "相关更正单": copy.deepcopy(corrections_for_census(cid)),
                })
            witness_id = str(package.get("复算见证编号", "")) if package else ""
            entry = {
                "id": seq,
                "比较编号": code,
                "统计周": week,
                "原分析id": analysis_id,
                "原分析主题": str(analysis.get("分析主题", "")),
                "覆盖区域": "、".join(summary["regions"]),
                "区域合计": format_region_totals(summary),
                "合计数量": summary["total"],
                "东区处置": east_note,
                "提交人": operator,
                "提交时间": now_str(),
                "状态": "已发出",
                "status": "已发出",
                "来源回交包id": int(package["id"]) if package is not None else "",
                "复算见证编号": witness_id,
                "暂缓原因": "",
                "续办入口": "",
                "备注说明": str(values.get("备注说明", "") or ""),
                "mode": "submit",
                "region_totals": summary["region_totals"],
                "coverage_regions": summary["regions"],
                "batch_count": summary["batch_count"],
                # 不可变原输入快照：事后更正获批或补报都不改写这份比较。
                "input_snapshot": frozen_inputs,
                "input_fingerprint": canonical_fingerprint(frozen_inputs),
                "issued_at": now_str(),
                "immutable": True,
                "pending": False,
                "abnormal": False,
            }
            rows.append(entry)
            return entry, None


# ── 演练场景一键载入（供界面演示与验收走查，幂等） ───────────────────────────

DEMO_WEEK = "2026-W49"
DEMO_MARKER = "[周度演练场景:2026-W49]"


def bootstrap_demo_scenario(approve_east_correction: bool = False) -> dict[str, Any]:
    """按任务场景构造完整数据：北18/南12 原包、东补报8、东9勘误、两区30旧比较。

    幂等：已存在带演练标记的东区确认单时复用，不重复造数。
    """
    from app.services import service_for

    census_svc = service_for("population_census")
    correction_svc = service_for("census_correction")
    package_svc: WeeklyPackageService = service_for("weekly_package")  # type: ignore[assignment]
    comparison_svc: RegionalComparisonService = service_for("regional_comparison")  # type: ignore[assignment]
    analysis_svc = service_for("data_analysis")

    # 原分析（数据分析模块中的实际分析点）
    analysis_rows = store.rows("data_analysis")
    analysis = next(
        (r for r in analysis_rows if DEMO_MARKER in str(r.get("备注说明", ""))), None
    )
    if analysis is None:
        analysis, _ = analysis_svc.create_entry({
            "分析主题": "2026-W49 北南东三区种群数量周度比较（复算）",
            "数据来源": "population_census",
            "分析方法": "周度批次汇总+勘误版本核验",
            "分析结论": "",
            "可视化产出": "",
            "分析人": "王国栋",
            "分析日期": "2026-12-02",
            "备注说明": DEMO_MARKER + "原分析实际点",
        })
    aid = int(analysis["id"])

    def ensure_batch(region: str, count: int, person: str) -> dict[str, Any]:
        existing = next(
            (r for r in store.rows("population_census")
             if str(r.get("普查区域", "")) == region
             and DEMO_MARKER in str(r.get("备注说明", ""))),
            None,
        )
        if existing is not None:
            return existing
        batch, error = census_svc.register_weekly_batch({
            "统计周": DEMO_WEEK, "区域": region, "数量": count,
            "物种": "周度区域种群", "普查人": person,
            "备注": f"{DEMO_MARKER}{region}原包{count}只",
        })
        if error:
            raise RuntimeError(error)
        return batch

    north = ensure_batch("北区", 18, "北区普查员")
    south = ensure_batch("南区", 12, "南区普查员")
    east = ensure_batch("东区", 8, "东区普查员")

    # 东区 9 只晚到勘误（默认待核准）
    correction = next(
        (c for c in corrections_for_census(int(east["id"]))
         if str(c.get("更正读数")) == "9" or c.get("更正读数") == 9),
        None,
    )
    if correction is None:
        correction, error = correction_svc.register_correction({
            "关联普查单id": east["id"],
            "统计周": DEMO_WEEK,
            "更正范围": "东区2026-W49周度种群数量读数（8只→9只）",
            "原读数": 8,
            "更正读数": 9,
            "有效时间": DEMO_WEEK,
            "更正原因": "晚到勘误：东区同步计数漏计1只",
            "登记人": "东区普查员",
        })
        if error:
            raise RuntimeError(error)
    cid = int(correction["id"])
    if approve_east_correction and correction.get("status") == "待核准":
        correction, _ = correction_svc.review_correction(
            cid, True, operator="审核负责人", note="勘误材料齐全，核准并对2026-W49本周有效"
        )

    # 此前已发出的两区正式比较（30）
    old_pkg = package_svc.list_for_analysis(aid)
    old_package = next(
        (p for p in old_pkg if p.get("包编号", "").endswith("-OLD2")), None
    )
    if old_package is None:
        old_package, err = package_svc.create_package({
            "统计周": DEMO_WEEK, "原分析id": aid,
            "包编号": f"PKG-2026W49-{aid:03d}-OLD2",
            "census_ids": [north["id"], south["id"]],
            "办理人": "王国栋",
            "备注说明": DEMO_MARKER + "仅北南原包",
        })
        if err:
            raise RuntimeError(err)
        old_package, _ = package_svc.handback(int(old_package["id"]), "王国栋")
        old_cmp, err = comparison_svc.submit({
            "原分析id": aid, "package_id": int(old_package["id"]), "mode": "submit",
            "提交人": "研究负责人", "备注说明": DEMO_MARKER + "此前两区正式比较",
        })
        if err:
            raise RuntimeError(err)
        old_comparison_id = int(old_cmp["id"])
    else:
        old_comparison_id = next(
            (c["id"] for c in comparison_svc.list_for_analysis(aid)
             if c.get("合计数量") == 30 and c.get("状态") == "已发出"), None
        )

    # 含东区的当前复算包：每次引导都按当前核准状态重新回交一次，
    # 保证「待核准→已核准」切换后包内最新复算结果反映有效版本；
    # 已正式发出的比较不受影响（比较各自冻结快照）。
    pkg = next((p for p in package_svc.list_for_analysis(aid)
                if p.get("包编号", "").endswith("-WITH-EAST")), None)
    if pkg is None:
        pkg, err = package_svc.create_package({
            "统计周": DEMO_WEEK, "原分析id": aid,
            "包编号": f"PKG-2026W49-{aid:03d}-WITH-EAST",
            "census_ids": [north["id"], south["id"], east["id"]],
            "办理人": "王国栋",
            "备注说明": DEMO_MARKER + "北南原包+东区补报",
        })
        if err:
            raise RuntimeError(err)
    pkg, _ = package_svc.handback(int(pkg["id"]), "研究负责人")

    return {
        "week": DEMO_WEEK,
        "analysis_id": aid,
        "north_census_id": north["id"],
        "south_census_id": south["id"],
        "east_census_id": east["id"],
        "east_correction_id": cid,
        "east_correction_status": correction.get("status"),
        "old_two_district_comparison_id": old_comparison_id,
        "current_package_id": int(pkg["id"]),
        "current_package_total": pkg.get("合计数量"),
        "current_package_batches": [
            {"区域": s.get("区域"), "采用版本": s.get("采用版本"), "采用读数": s.get("采用读数")}
            for s in pkg.get("adopted_batches", [])
        ],
    }
