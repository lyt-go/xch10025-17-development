"""周度分析复算包 / 普查更正 / 区域比较专用接口。

通用资源路由（/api/{module}、/api/{module}/{id}/actions）之外，
这里提供场景化的工作流端点，全部复用 app.services 中的领域逻辑：

- POST /api/weekly/batches                         登记周度区域普查批次（直接形成已确认单）
- POST/GET /api/population_census/{id}/corrections 原确认单上登记/查询更正
- POST /api/census_correction/{cid}/approve|reject 更正审核
- GET  /api/weekly/census-region/{region}/trace     同一区域原确认+替代读数+批准时间
- /api/data_analysis/{aid}/weekly-packages          原分析的复算包
- /api/weekly/packages/{pid}/handback               办理回交（出具复算见证）
- /api/weekly/packages/{pid}/adopted-batches/export 导出真正采用的普查批次 CSV
- /api/data_analysis/{aid}/regional-comparisons    从原分析实际点提交/暂缓区域比较
- /api/weekly/comparisons[/{cid}]                  区域比较查询（含不可变输入快照）
- POST /api/weekly/bootstrap-demo                   一键载入任务演练场景（幂等）
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.services import service_for
from app.services.recompute import bootstrap_demo_scenario

router = APIRouter(prefix="/api", tags=["周度复算与区域比较"])


class ValuesPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


class ReviewPayload(BaseModel):
    核准人: str | None = None
    核准时间: str | None = None
    remark: str | None = None
    operator: str | None = None
    reviewed_at: str | None = None
    note: str | None = None


class HandbackPayload(BaseModel):
    办理人: str | None = None
    operator: str | None = None


class ComparisonPayload(BaseModel):
    package_id: int | None = None
    census_ids: list[int] | None = None
    统计周: str | None = None
    week: str | None = None
    mode: str = "submit"
    reason: str | None = None
    暂缓原因: str | None = None
    提交人: str | None = None
    operator: str | None = None
    备注说明: str | None = None


class BootstrapPayload(BaseModel):
    approve_east_correction: bool = False


def _ok(message: str, entry: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"ok": True, "message": message, "entry": entry}


def _fail(message: str, status_code: int = 400) -> None:
    raise HTTPException(status_code=status_code, detail=message)


def _csv_response(content: str, filename: str) -> StreamingResponse:
    return StreamingResponse(
        iter([content]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── 周度普查批次（普查员补报） ──────────────────────────────────────────────

@router.post("/weekly/batches")
def register_weekly_batch(payload: ValuesPayload) -> dict[str, Any]:
    service = service_for("population_census")
    entry, error = service.register_weekly_batch(payload.values)
    if error:
        _fail(error)
    return _ok(f"周度区域普查批次已登记并确认为普查单 #{entry['id']}（{entry['普查区域']} {entry['目击数量']}只）", entry)


# ── 种群普查更正单 ──────────────────────────────────────────────────────────

@router.post("/population_census/{entry_id}/corrections")
def create_correction(entry_id: int, payload: ValuesPayload) -> dict[str, Any]:
    census = service_for("population_census").get_entry(entry_id)
    if census is None:
        _fail(f"普查确认单 {entry_id} 不存在", status_code=404)
    values = dict(payload.values)
    values.setdefault("关联普查单id", entry_id)
    service = service_for("census_correction")
    correction, error = service.register_correction(values)
    if error:
        _fail(error)
    return _ok(
        f"已在原确认单 #{entry_id}（{census.get('普查区域')} {census.get('目击数量')}只）"
        f"上登记更正单 #{correction['id']}，状态「待核准」；原确认数值保持不变",
        correction,
    )


@router.get("/population_census/{entry_id}/corrections")
def list_corrections(entry_id: int, week: str | None = None) -> dict[str, Any]:
    trace = service_for("census_correction").trace_for_census(entry_id, week)
    if not trace.get("found"):
        _fail(f"普查确认单 {entry_id} 不存在", status_code=404)
    return trace


@router.get("/weekly/census-region/{region}/trace")
def region_census_trace(region: str, week: str | None = None) -> dict[str, Any]:
    return service_for("census_correction").trace_region(region, week)


@router.post("/census_correction/{correction_id}/approve")
def approve_correction(correction_id: int, payload: ReviewPayload | None = None) -> dict[str, Any]:
    payload = payload or ReviewPayload()
    service = service_for("census_correction")
    entry, message = service.review_correction(
        correction_id, True,
        operator=payload.核准人 or payload.operator,
        reviewed_at=payload.核准时间 or payload.reviewed_at,
        note=payload.note or payload.remark,
    )
    if entry is None:
        _fail(message)
    return _ok(message, entry)


@router.post("/census_correction/{correction_id}/reject")
def reject_correction(correction_id: int, payload: ReviewPayload | None = None) -> dict[str, Any]:
    payload = payload or ReviewPayload()
    service = service_for("census_correction")
    entry, message = service.review_correction(
        correction_id, False,
        operator=payload.核准人 or payload.operator,
        reviewed_at=payload.核准时间 or payload.reviewed_at,
        note=payload.note or payload.remark,
    )
    if entry is None:
        _fail(message)
    return _ok(message, entry)


# ── 原分析上的周度复算包 ───────────────────────────────────────────────────

@router.post("/data_analysis/{analysis_id}/weekly-packages")
def create_weekly_package(analysis_id: int, payload: ValuesPayload) -> dict[str, Any]:
    analysis = service_for("data_analysis").get_entry(analysis_id)
    if analysis is None:
        _fail(f"分析记录 {analysis_id} 不存在", status_code=404)
    values = dict(payload.values)
    values["原分析id"] = analysis_id
    service = service_for("weekly_package")
    package, error = service.create_package(values)
    if error:
        _fail(error)
    return _ok(f"周度分析复算包「{package['包编号']}」已创建，纳入 {len(package.get('batch_refs', []))} 个普查批次", package)


@router.get("/data_analysis/{analysis_id}/weekly-packages")
def list_weekly_packages(analysis_id: int) -> dict[str, Any]:
    service = service_for("weekly_package")
    items = service.list_for_analysis(analysis_id)
    return {"analysis_id": analysis_id, "items": items, "total": len(items)}


@router.get("/weekly/packages/{package_id}")
def get_weekly_package(package_id: int) -> dict[str, Any]:
    package = service_for("weekly_package").get_entry(package_id)
    if package is None:
        _fail(f"周度复算包 {package_id} 不存在", status_code=404)
    return package


@router.post("/weekly/packages/{package_id}/handback")
def handback_package(package_id: int, payload: HandbackPayload | None = None) -> dict[str, Any]:
    payload = payload or HandbackPayload()
    service = service_for("weekly_package")
    package, message = service.handback(package_id, payload.办理人 or payload.operator)
    if package is None:
        _fail(message)
    return _ok(message, package)


@router.get("/weekly/packages/{package_id}/adopted-batches/export")
def export_adopted_batches(package_id: int) -> StreamingResponse:
    service = service_for("weekly_package")
    rendered = service.adopted_batches_csv(package_id)
    if rendered is None:
        _fail(f"周度复算包 {package_id} 不存在", status_code=404)
    content, filename = rendered
    if not service.get_entry(package_id).get("adopted_batches"):
        _fail("该复算包尚未办理回交复算，没有真正采用的普查批次可导出", status_code=409)
    return _csv_response(content, filename)


@router.get("/data_analysis/{analysis_id}/adopted-batches/export")
def export_adopted_batches_for_analysis(
    analysis_id: int, package_id: int | None = None
) -> StreamingResponse:
    package_svc = service_for("weekly_package")
    if package_id is not None:
        package = package_svc.get_entry(package_id)
        if package is None or int(package.get("原分析id") or 0) != analysis_id:
            _fail("复算包不属于该原分析", status_code=404)
    else:
        package = package_svc.latest_for_analysis(analysis_id)
        if package is None:
            _fail("该分析还没有周度复算包", status_code=404)
    rendered = package_svc.adopted_batches_csv(int(package["id"]))
    if rendered is None:
        _fail("复算包不存在", status_code=404)
    content, filename = rendered
    if not package.get("adopted_batches"):
        _fail("该复算包尚未办理回交复算，没有真正采用的普查批次可导出", status_code=409)
    return _csv_response(content, filename)


# ── 区域比较：从原分析实际点提交 / 暂缓 ────────────────────────────────────

@router.post("/data_analysis/{analysis_id}/regional-comparisons")
def submit_regional_comparison(analysis_id: int, payload: ComparisonPayload) -> dict[str, Any]:
    analysis = service_for("data_analysis").get_entry(analysis_id)
    if analysis is None:
        _fail(f"分析记录 {analysis_id} 不存在", status_code=404)
    values = payload.model_dump(exclude_none=True)
    values["原分析id"] = analysis_id
    service = service_for("regional_comparison")
    comparison, error = service.submit(values)
    if error:
        _fail(error)
    if comparison.get("状态") == "已暂缓":
        return _ok(
            f"区域比较已暂缓登记（{comparison['比较编号']}）：{comparison['暂缓原因']}",
            comparison,
        )
    return _ok(
        f"区域比较 {comparison['比较编号']} 已正式发出：覆盖{comparison['覆盖区域']}，"
        f"合计{comparison['合计数量']}只；原输入快照已保存",
        comparison,
    )


@router.get("/data_analysis/{analysis_id}/regional-comparisons")
def list_regional_comparisons(analysis_id: int) -> dict[str, Any]:
    service = service_for("regional_comparison")
    items = service.list_for_analysis(analysis_id)
    return {"analysis_id": analysis_id, "items": items, "total": len(items)}


@router.get("/weekly/comparisons")
def list_all_comparisons() -> dict[str, Any]:
    service = service_for("regional_comparison")
    items = service.list_all()
    return {"items": items, "total": len(items)}


@router.get("/weekly/comparisons/{comparison_id}")
def get_regional_comparison(comparison_id: int) -> dict[str, Any]:
    comparison = service_for("regional_comparison").get_entry(comparison_id)
    if comparison is None:
        _fail(f"区域比较 {comparison_id} 不存在", status_code=404)
    return comparison


# ── 演练场景 ────────────────────────────────────────────────────────────────

@router.post("/weekly/bootstrap-demo")
def bootstrap_demo(payload: BootstrapPayload | None = None) -> dict[str, Any]:
    payload = payload or BootstrapPayload()
    summary = bootstrap_demo_scenario(approve_east_correction=payload.approve_east_correction)
    return _ok("周度三区演练场景已就绪（幂等，重复调用不会重复造数）", summary)
