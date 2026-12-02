#!/usr/bin/env python3
"""周度三区复算场景的端到端验收脚本（仅用标准库，直连运行中的后端）。

覆盖任务书全部硬规则：
- 北18/南12 原包回交；东区补报8；东区9只晚到勘误待核准；
- 待核准9不替换原8 → 新比较合计38，且只采用当时有效读数；
- 已核准9且对本周有效 → 新比较合计39，记录真正核准时间与所用版本；
- 已发出的38比较冻结原输入，事后核准不改写；此前两区30比较保持30；
- 暂缓必须给东区待核原因并保留从原回交续办入口；
- 每个实际批次只计一次（重复 census_id 去重）；
- 导出真正采用的普查批次 CSV；同一区域可查原确认/替代读数/批准时间。

用法：python3 verify_scenario.py [BASE_URL]
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8012"
WEEK = "2026-W49"
FAILURES: list[str] = []
CHECKS = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global CHECKS
    CHECKS += 1
    mark = "PASS" if condition else "FAIL"
    print(f"[{mark}] {name}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        FAILURES.append(f"{name} {detail}")


def call(method: str, path: str, body: dict | None = None, *, raw: bool = False):
    url = BASE + path
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            text = resp.read().decode("utf-8")
            if raw:
                return resp.status, text
            return resp.status, json.loads(text) if text else {}
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8", errors="replace")
        if raw:
            return exc.code, text
        try:
            return exc.code, json.loads(text)
        except json.JSONDecodeError:
            return exc.code, {"detail": text}


def must_ok(name: str, status: int, payload: dict) -> dict:
    ok = status == 200 and payload.get("ok") is True
    check(name, ok, f"status={status} payload={str(payload)[:300]}")
    return payload.get("entry") or payload


def create_analysis(title: str) -> int:
    status, payload = call("POST", "/api/data_analysis", {
        "values": {
            "分析主题": title,
            "数据来源": "population_census",
            "分析方法": "周度批次汇总+勘误版本核验",
            "分析结论": "",
            "可视化产出": "",
            "分析人": "王国栋",
            "分析日期": "2026-12-02",
            "备注说明": f"验收脚本-{title}",
        }
    })
    entry = must_ok(f"登记原分析「{title}」", status, payload)
    return int(entry["id"])


def register_batch(region: str, count: int, person: str) -> int:
    status, payload = call("POST", "/api/weekly/batches", {
        "values": {"统计周": WEEK, "区域": region, "数量": count, "普查人": person}
    })
    entry = must_ok(f"登记{region}批次 {count} 只", status, payload)
    return int(entry["id"])


def create_package(aid: int, census_ids: list[int], code: str | None = None) -> dict:
    values: dict = {"统计周": WEEK, "census_ids": census_ids, "办理人": "王国栋"}
    if code:
        values["包编号"] = code
    status, payload = call("POST", f"/api/data_analysis/{aid}/weekly-packages", {"values": values})
    return must_ok(f"创建复算包({census_ids})", status, payload)


def handback(pid: int, operator: str = "王国栋") -> dict:
    status, payload = call("POST", f"/api/weekly/packages/{pid}/handback", {"办理人": operator})
    return must_ok(f"办理回交 P{pid}", status, payload)


def submit_comparison(aid: int, body: dict) -> dict:
    status, payload = call("POST", f"/api/data_analysis/{aid}/regional-comparisons", body)
    return must_ok(f"提交区域比较 mode={body.get('mode','submit')}", status, payload)


def get_comparison(cid: int) -> dict:
    status, payload = call("GET", f"/api/weekly/comparisons/{cid}")
    check(f"读取比较 C{cid}", status == 200, str(payload)[:200])
    return payload


def correction_on(census_id: int, new_count: int, scope: str = "东区周度读数勘误") -> dict:
    status, payload = call("POST", f"/api/population_census/{census_id}/corrections", {
        "values": {
            "统计周": WEEK,
            "更正范围": scope,
            "原读数": 8,
            "更正读数": new_count,
            "有效时间": WEEK,
            "更正原因": "晚到勘误",
            "登记人": "东区普查员",
        }
    })
    return must_ok(f"登记{new_count}只更正(普查单#{census_id})", status, payload)


def east_snapshot(comparison: dict) -> dict:
    for item in comparison["input_snapshot"]:
        snap = item["batch_snapshot"]
        if "东" in snap["区域"]:
            return snap
    raise AssertionError("比较中没有东区批次")


# ── 0. 健康 ────────────────────────────────────────────────────────────────
status, health = call("GET", "/api/health")
check("健康检查", status == 200 and health.get("ok") is True, str(health))

# ── 1. 基础场景：北18 南12 东8 + 待核准9 ─────────────────────────────────
aid = create_analysis("2026-W49 三区种群数量周度比较（验收主流程）")
north = register_batch("北区", 18, "北区普查员")
south = register_batch("南区", 12, "南区普查员")
east = register_batch("东区", 8, "东区普查员")
check("批次编号各不相同", len({north, south, east}) == 3, f"{north},{south},{east}")

# 1a. 此前已发出的两区正式比较 = 30（冻结）
aid_old = create_analysis("2026-W49 北南两区周度比较（此前已发出）")
pkg0 = create_package(aid_old, [north, south], code=f"PKG-{WEEK.replace('-','')}-OLD30")
handback(int(pkg0["id"]))
cmp0 = submit_comparison(aid_old, {"package_id": int(pkg0["id"]), "mode": "submit", "提交人": "研究负责人"})
cmp0_id = int(cmp0["id"])
check("两区旧比较合计=30", int(cmp0["合计数量"]) == 30, f"got {cmp0.get('合计数量')}")
check("两区旧比较覆盖=北区、南区", cmp0["覆盖区域"] == "北区、南区", cmp0["覆盖区域"])
check("两区旧比较状态=已发出", cmp0["状态"] == "已发出", cmp0["状态"])
check("旧比较输入不含东区", all("东" not in s["batch_snapshot"]["区域"] for s in cmp0["input_snapshot"]))

# 1b. 东区 9 只更正，尚未核准
corr_pending = correction_on(east, 9)
kp_id = int(corr_pending["id"])
check("新更正状态=待核准", corr_pending["status"] == "待核准" or corr_pending.get("状态") == "待核准",
      str({k: corr_pending.get(k) for k in ("status", "状态")}))

trace_status, trace = call("GET", f"/api/population_census/{east}/corrections?week={WEEK}")
check("更正追溯接口200", trace_status == 200, str(trace)[:200])
check("原确认读数仍为8（未被擦除）", int(trace["original"]["目击数量"]) == 8, str(trace["original"]))
check("同一单能查到替代读数9", any(int(c.get("更正读数", 0)) == 9 for c in trace["corrections"]), "")
check("待核准时有效解析仍为原确认8", trace["effective"]["采用版本"] == "原确认"
      and int(trace["effective"]["采用读数"]) == 8, str(trace["effective"].get("采用版本")))

# 1c. 含东区的复算包回交 → 38，东区用原确认
pkg1 = create_package(aid, [north, south, east], code=f"PKG-{WEEK.replace('-','')}-EAST8")
pkg1_id = int(pkg1["id"])
pkg1_back = handback(pkg1_id)
check("回交包合计=38（18+12+8）", int(pkg1_back["合计数量"]) == 38, str(pkg1_back["合计数量"]))
check("回交覆盖三区", pkg1_back["覆盖区域"] == "北区、南区、东区", pkg1_back["覆盖区域"])
check("回交出具复算见证编号", bool(pkg1_back.get("复算见证编号")), str(pkg1_back.get("复算见证编号")))
witness = pkg1_back["witnesses"][-1]
check("见证含输入指纹", bool(witness.get("输入指纹")), "")
east_w = [b for b in witness["批次见证"] if "东" in b["区域"]][0]
check("见证中东区采用原确认8", east_w["采用版本"] == "原确认" and east_w["采用读数"] == 8, str(east_w))

# 1d. 从原分析实际点提交新比较 → 38，只用当时有效的东区读数
cmp1 = submit_comparison(aid, {"package_id": pkg1_id, "mode": "submit", "提交人": "研究员"})
cmp1_id = int(cmp1["id"])
check("38比较已发出", cmp1["状态"] == "已发出", cmp1["状态"])
check("38比较合计=38", int(cmp1["合计数量"]) == 38, str(cmp1["合计数量"]))
check("38比较区域合计串", cmp1["区域合计"] == "北区18只、南区12只、东区8只", cmp1["区域合计"])
e1 = east_snapshot(cmp1)
check("38比较东区采用版本=原确认", e1["采用版本"] == "原确认", e1["采用版本"])
check("38比较东区采用读数=8", int(e1["采用读数"]) == 8, str(e1["采用读数"]))
check("38比较记录了待核准9更正但未采用",
      any(int(p["id"]) == kp_id and int(p["更正读数"]) == 9 for p in e1["待核准更正"]),
      str(e1["待核准更正"]))
check("38比较保存了普查单原件", all(item.get("普查单原件") for item in cmp1["input_snapshot"]))
check("38比较有输入指纹且标记不可变", bool(cmp1.get("input_fingerprint")) and cmp1.get("immutable") is True, "")

# 1e. 去重：同一批次在请求里出现多次只计一次
pkg_dup = create_package(aid, [north, north, south, east, east], code=f"PKG-{WEEK.replace('-','')}-DEDUP")
pkg_dup_back = handback(int(pkg_dup["id"]))
check("重复批次去重后仍为3个批次", pkg_dup_back["adopted_batches"] and len(pkg_dup_back["adopted_batches"]) == 3,
      str(len(pkg_dup_back.get("adopted_batches", []))))
check("去重后合计仍=38", int(pkg_dup_back["合计数量"]) == 38, str(pkg_dup_back["合计数量"]))

# 1f. 导出真正采用的普查批次 CSV
csv_status, csv_text = call("GET", f"/api/weekly/packages/{pkg1_id}/adopted-batches/export", raw=True)
check("导出采用批次CSV 200", csv_status == 200, csv_text[:200])
for token in ("批次序号", "北区", "南区", "东区", "18", "12", "8", "原确认", "待核准更正(未采用)"):
    check(f"CSV包含「{token}」", token in csv_text, csv_text[:300])
check("CSV未把待核准9当作采用读数列", "已核准更正" not in csv_text, csv_text[:400])

# 1g. 只有北南的包不能自称三区：创建仅两区包并提交，服务端推导覆盖
pkg_two = create_package(aid, [north, south], code=f"PKG-{WEEK.replace('-','')}-TWOONLY")
handback(int(pkg_two["id"]))
cmp_two = submit_comparison(aid, {"package_id": int(pkg_two["id"]), "mode": "submit"})
check("仅北南比较合计=30且不覆盖东区", int(cmp_two["合计数量"]) == 30 and "东区" not in cmp_two["覆盖区域"],
      f"{cmp_two.get('合计数量')} {cmp_two.get('覆盖区域')}")
check("两区比较东区处置说明未纳入", "未纳入东区" in cmp_two["东区处置"], cmp_two["东区处置"])

# ── 2. 暂缓流程：给原因 + 保留从原回交续办入口 ─────────────────────────────
aid_post = create_analysis("2026-W49 三区比较（暂缓待东区复核）")
pkg_post = create_package(aid_post, [north, south, east], code=f"PKG-{WEEK.replace('-','')}-POSTPONE")
handback(int(pkg_post["id"]))
cmp_hold = submit_comparison(aid_post, {
    "package_id": int(pkg_post["id"]),
    "mode": "postpone",
    "reason": "东区9只勘误审核尚未受理完成，需待东区复核核准后再提交三区比较",
    "提交人": "研究员",
})
hold_id = int(cmp_hold["id"])
check("暂缓记录状态=已暂缓", cmp_hold["状态"] == "已暂缓", cmp_hold["状态"])
check("暂缓原因含东区待核与9只", "东区" in cmp_hold["暂缓原因"] and "9" in cmp_hold["暂缓原因"], cmp_hold["暂缓原因"])
check("保留续办入口(指向原分析+原回交包)",
      cmp_hold.get("续办入口") == f"/data_analysis?focus={aid_post}&package={pkg_post['id']}"
      and cmp_hold.get("resume", {}).get("package_id") == int(pkg_post["id"]),
      str(cmp_hold.get("续办入口")))

# 通用动作路径：在原分析上直接执行「暂缓三区比较」（remark 携带原因）
status, payload = call("POST", f"/api/data_analysis/{aid}/actions", {
    "action": "暂缓三区比较",
    "remark": "通用动作暂缓：东区9只更正待核准，先不提交",
})
check("通用动作「暂缓三区比较」成功", status == 200 and payload.get("ok") is True, str(payload)[:300])
post_list_status, post_list = call("GET", f"/api/data_analysis/{aid}/regional-comparisons")
holds_for_aid = [c for c in post_list["items"] if c["状态"] == "已暂缓"]
check("原分析下出现通用动作登记的暂缓", len(holds_for_aid) >= 1 and "待核准" in holds_for_aid[-1]["暂缓原因"] or
      (holds_for_aid and "东区" in holds_for_aid[-1]["暂缓原因"]), str([c["暂缓原因"] for c in holds_for_aid]))

# ── 3. 核准9 → 新比较39；旧38/30 原样保留 ─────────────────────────────────
status, payload = call("POST", f"/api/census_correction/{kp_id}/approve", {
    "核准人": "审核负责人", "核准时间": "2026-12-02 10:30:00",
    "note": "勘误材料齐全，核准并对2026-W49本周有效",
})
corr_approved = must_ok("核准东区9只更正（专用端点）", status, payload)
check("更正状态=已核准", corr_approved["status"] == "已核准", corr_approved.get("status"))
check("记录真正核准时间", corr_approved.get("核准时间") == "2026-12-02 10:30:00", str(corr_approved.get("核准时间")))
check("核准后原普查单数量仍是8", int(call("GET", f"/api/population_census/{east}")[1]["目击数量"]) == 8, "")

# 同一回交包重新复算 → 采用已核准更正9 → 39
pkg1_again = handback(pkg1_id, "王国栋")
check("核准后复算合计=39（18+12+9）", int(pkg1_again["合计数量"]) == 39, str(pkg1_again["合计数量"]))
east_now = [s for s in pkg1_again["adopted_batches"] if "东" in s["区域"]][0]
check("复算中东区版本=已核准更正", east_now["采用版本"] == "已核准更正", east_now["采用版本"])
check("复算中东区读数=9", int(east_now["采用读数"]) == 9, str(east_now["采用读数"]))
check("复算快照带出核准时间", east_now.get("核准时间") == "2026-12-02 10:30:00", str(east_now.get("核准时间")))

# 从新比较核验：核准后提交的新比较 = 39
cmp3 = submit_comparison(aid, {"package_id": pkg1_id, "mode": "submit", "提交人": "研究员"})
cmp3_id = int(cmp3["id"])
check("核准后新比较合计=39", int(cmp3["合计数量"]) == 39, str(cmp3["合计数量"]))
e3 = east_snapshot(cmp3)
check("39比较东区采用已核准更正9", e3["采用版本"] == "已核准更正" and int(e3["采用读数"]) == 9,
      f"{e3['采用版本']}/{e3['采用读数']}")
check("39比较保存原确认8备查", int(e3["原确认读数"]) == 8, str(e3["原确认读数"]))

# 旧比较不可变：38 与 30 依旧
cmp1_after = get_comparison(cmp1_id)
check("已发出的38比较未被改写（仍38）", int(cmp1_after["合计数量"]) == 38, str(cmp1_after["合计数量"]))
e1_after = east_snapshot(cmp1_after)
check("38比较快照中东区仍为原确认8", e1_after["采用版本"] == "原确认" and int(e1_after["采用读数"]) == 8,
      f"{e1_after['采用版本']}/{e1_after['采用读数']}")
cmp0_after = get_comparison(cmp0_id)
check("此前两区30比较仍为30、未变三区", int(cmp0_after["合计数量"]) == 30 and cmp0_after["覆盖区域"] == "北区、南区",
      f"{cmp0_after['合计数量']} {cmp0_after['覆盖区域']}")

# 导出现在反映最新采用（39/更正版本），但不影响历史比较
csv3_status, csv3_text = call("GET", f"/api/weekly/packages/{pkg1_id}/adopted-batches/export", raw=True)
check("核准后CSV含9与已核准更正", "9" in csv3_text and "已核准更正" in csv3_text and "2026-12-02 10:30:00" in csv3_text,
      csv3_text[:400])

# 追溯接口现在能在同一区域看到原确认、替代读数与真正批准时间
trace2_status, trace2 = call("GET", f"/api/population_census/{east}/corrections?week={WEEK}")
eff = trace2["effective"]
check("追溯：有效解析切换为更正9", eff["采用版本"] == "已核准更正" and int(eff["采用读数"]) == 9, str(eff))
check("追溯：原确认8仍在", int(trace2["original"]["目击数量"]) == 8, "")
approved_corr = [c for c in trace2["corrections"] if c["status"] == "已核准"][0]
check("追溯：更正单含真正核准时间", bool(approved_corr.get("核准时间")), str(approved_corr))

# ── 4. 独立的「已核准9」新批次 + 通用动作核准路径 ─────────────────────────
aid_b = create_analysis("2026-W49 独立核准9核验")
east_b = register_batch("东区", 8, "东区普查员")  # 同区域第二条原确认
corr_b = correction_on(east_b, 9, scope="东区第二条确认单勘误")
# 用通用动作接口核准（不带显式时间，服务端盖时间戳）
act_status, act_payload = call("POST", f"/api/census_correction/{corr_b['id']}/actions", {"action": "核准"})
check("通用动作核准更正成功", act_status == 200 and act_payload.get("ok") is True
      and act_payload["entry"]["status"] == "已核准" and bool(act_payload["entry"].get("核准时间")),
      str(act_payload)[:300])
pkg_b = create_package(aid_b, [north, south, east_b], code=f"PKG-{WEEK.replace('-','')}-APPROVED9")
handback(int(pkg_b["id"]))
cmp_b = submit_comparison(aid_b, {"package_id": int(pkg_b["id"]), "mode": "submit"})
check("独立已核准9场景新比较=39", int(cmp_b["合计数量"]) == 39, str(cmp_b.get("合计数量")))
eb = east_snapshot(cmp_b)
check("独立场景采用已核准更正9", eb["采用版本"] == "已核准更正" and int(eb["采用读数"]) == 9, str(eb))

# 重复核准应被拒绝
dup_status, dup_payload = call("POST", f"/api/census_correction/{corr_b['id']}/actions", {"action": "核准"})
check("已核准更正不能重复审核", dup_status == 200 and dup_payload.get("ok") is False, str(dup_payload)[:200])

# ── 5. 独立的「尚未核准9」新比较（全新东区单，全程不核准） ─────────────────
aid_c = create_analysis("2026-W49 独立待核准9核验")
east_c = register_batch("东区", 8, "东区普查员")
corr_c = correction_on(east_c, 9, scope="东区待核准勘误")
pkg_c = create_package(aid_c, [north, south, east_c], code=f"PKG-{WEEK.replace('-','')}-PENDING9")
handback(int(pkg_c["id"]))
cmp_c = submit_comparison(aid_c, {"package_id": int(pkg_c["id"]), "mode": "submit"})
check("独立待核准9场景新比较=38（9不生效）", int(cmp_c["合计数量"]) == 38, str(cmp_c.get("合计数量")))
ec = east_snapshot(cmp_c)
check("独立待核准场景采用原确认8", ec["采用版本"] == "原确认" and int(ec["采用读数"]) == 8, str(ec))
check("独立待核准场景仍挂着待核准更正", len(ec["待核准更正"]) == 1 and int(ec["待核准更正"][0]["id"]) == int(corr_c["id"]), "")

# ── 6. 列表/总览接口 ─────────────────────────────────────────────────────
lst_status, lst = call("GET", "/api/weekly/comparisons")
check("全部比较列表可读", lst_status == 200 and lst["total"] >= 6, f"total={lst.get('total')}")
cl_status, cl = call("GET", "/api/census_correction?size=50")
check("通用更正单列表可读", cl_status == 200 and cl["total"] >= 3, f"total={cl.get('total')}")
pk_status, pk = call("GET", f"/api/data_analysis/{aid}/weekly-packages")
check("原分析下复算包列表", pk_status == 200 and pk["total"] >= 2, f"total={pk.get('total')}")

# ── 7. 演练场景幂等引导端点 ────────────────────────────────────────────────
b1_status, b1 = call("POST", "/api/weekly/bootstrap-demo", {"approve_east_correction": False})
check("演练场景引导成功", b1_status == 200 and b1.get("ok") is True, str(b1)[:300])
b2_status, b2 = call("POST", "/api/weekly/bootstrap-demo", {"approve_east_correction": False})
check("演练场景引导幂等", b2_status == 200 and b2["entry"]["east_census_id"] == b1["entry"]["east_census_id"],
      str(b2)[:200])

print("\n" + "=" * 70)
print(f"检查项 {CHECKS}，失败 {len(FAILURES)}")
if FAILURES:
    print("失败明细：")
    for f in FAILURES:
        print(" -", f)
    sys.exit(1)
print("全部验收断言通过 ✅")
