# 野生动物追踪与研究系统

生态学家、野外考察队员和数据分析师共同追踪野生动物活动轨迹，记录行为观测数据，分析种群迁徙规律后按研究周期汇总报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 物种登记 | `species_register` | 物种档案 | 物种名称、保护等级、分布区域 |
| 追踪设备 | `tracking_device` | 设备档案 | 设备编号、设备类型、佩戴对象 |
| 位置记录 | `location_record` | 位置数据 | 设备编号、经纬度、海拔高度 |
| 行为观测 | `behavior_observe` | 观测记录 | 观测对象、行为类型、起止时间 |
| 栖息地调查 | `habitat_survey` | 调查数据 | 调查区域、植被类型、水源距离 |
| 种群普查 | `population_census` | 普查记录 | 普查区域、目标物种、调查方法 |
| 迁徙路线 | `migration_track` | 迁徙路径 | 追踪个体、起点区域、途经区域 |
| 救护记录 | `rescue_record` | 救护档案 | 救护对象、发现地点、伤病情況 |
| 遗传样本 | `genetic_sample` | 样本档案 | 样本编号、来源个体、样本类型 |
| 巡护记录 | `patrol_record` | 巡护日志 | 巡护路线、巡护人员、发现情况 |
| 影像档案 | `photo_archive` | 影像记录 | 拍摄对象、拍摄地点、影像类型 |
| 研究成果 | `research_output` | 研究产出 | 成果标题、研究主题、作者团队 |
| 威胁评估 | `threat_assessment` | 评估报告 | 评估对象、威胁类别、威胁程度 |
| 装备管理 | `equipment_mgmt` | 装备档案 | 装备名称、装备类型、购入日期 |
| 公众宣教 | `public_education` | 宣教资料 | 资料名称、宣教主题、目标受众 |
| 合作项目 | `cooperation_project` | 项目档案 | 项目名称、合作机构、项目周期 |
| 数据分析 | `data_analysis` | 分析记录 | 分析主题、数据来源、分析方法 |
| 年度总结 | `annual_summary` | 总结报告 | 报告年份、覆盖物种、主要发现 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 周度分析复算包与三区区域比较（本期新增）

针对「同一统计周多区域普查批次回交、勘误待核、正式比较不可改写」的场景，在通用
18 模块之外新增三条工作流集合与专用接口（领域逻辑仍在 `app/services/`）：

| 集合 / 服务 | 说明 |
| --- | --- |
| `population_census`（扩展） | 周度区域批次可经 `POST /api/weekly/batches` 直接登记为「已确认」确认单（北区18/南区12/东区8 等）；原确认单数值永不被更正改写 |
| `census_correction` | 普查更正单：在原确认单上登记「更正范围 + 更正读数 + 有效时间」，状态 `待核准→已核准/已驳回`；只有已核准且对统计周有效的更正才替代原读数 |
| `weekly_package` | 周度分析复算包：挂在原 `data_analysis` 记录上，按普查单 id 归集批次（每批次只计一次），`办理回交` 时解析当期有效读数、生成复算结论与带输入指纹的「复算见证」 |
| `regional_comparison` | 区域比较：从原分析实际点提交；`已发出` 记录冻结全部原输入快照（含当时采用版本与待核准更正），事后核准不改写旧比较；`已暂缓` 记录必须带东区待核原因与 `resume` 续办入口 |

关键接口：

```text
POST /api/weekly/batches                          登记周度区域普查批次（直接已确认）
POST /api/population_census/{id}/corrections       在原确认单上登记更正（更正范围/读数/有效时间）
GET  /api/population_census/{id}/corrections      原确认 + 全部替代读数 + 核准时间 + 当期有效解析
GET  /api/weekly/census-region/{region}/trace     同一区域全部原确认单的版本追溯
POST /api/census_correction/{cid}/approve|reject  更正审核（盖真正核准时间）
POST /api/data_analysis/{aid}/weekly-packages     为原分析创建复算包（census_ids 去重）
GET  /api/data_analysis/{aid}/weekly-packages
POST /api/weekly/packages/{pid}/handback          办理回交：复算 + 出具本期复算见证
GET  /api/weekly/packages/{pid}/adopted-batches/export   导出「真正采用的普查批次」CSV
POST /api/data_analysis/{aid}/regional-comparisons        提交(mode=submit)或暂缓(mode=postpone)
GET  /api/data_analysis/{aid}/regional-comparisons         原分析下的比较历史
GET  /api/weekly/comparisons/{cid}                比较详情（含不可变 input_snapshot）
POST /api/data_analysis/{aid}/actions             通用动作「提交区域比较」「暂缓三区比较」
POST /api/weekly/bootstrap-demo                   幂等载入北18/南12/东8+9勘误演练场景
```

业务不变量（由 `app/services/recompute.py` 与 `census_correction.py` 强制）：

- 待核准的 9 只更正不生效：东区当期仍用原确认 8 只 → 北18+南12+东8 = **38**；
- 9 只更正已核准且对本周有效后，新比较采用更正读数 → **39**，并记录真正核准时间；
- 已正式发出的 38 比较与此前仅北南两区的 30 比较均保存原输入，后续补报/核准不会改写；
- 覆盖范围由实际批次推导：只有北、南批次的结果只能自称两区 30，不能自称覆盖三区；
- 同一普查批次在一个复算/比较中只计一次（按普查单 id 去重）。

前端入口：左侧导航「周度复算包」(`/weekly`) 为全局回交结果与比较总览；
「数据分析」每行有「详情/复算见证」打开原分析详情抽屉（`/data_analysis?focus=<id>&package=<pid>`
可从回交结果直达并定位复算包）；「种群普查」每行有「更正与版本」抽屉，
页头有「登记周度区域批次」。
