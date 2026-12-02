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

## 样区切换与普查接续

旧库的普查区域文本（如“南滩”）迁移为可独立核实的样区标识 S1、S2。
旧记录没有真实采样表，继续按整片原区域查询，不自动分配到任何样区；
样区实际执行单独计，不改变旧区总数（18 只不会变成 36 只）。
领域逻辑在 `backend/app/services/sample_site.py`，接口在 `/api/sample/*`，
页面入口为前端“样区切换”（`/sample-sites`）。

主要接口：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| POST | `/api/sample/legacy-census/migrate` | 旧区域文本迁移为样区标识，存量整片保留 |
| GET | `/api/sample/legacy-census` | 存量报告按整片原区域查询 |
| POST | `/api/sample/site-switch/fail` | 模拟切换中断（迁移服务停摆，旧入口应急受理） |
| POST | `/api/sample/site-switch/resume` | 中断后继续切换 |
| POST | `/api/sample/site-switch/restore-entrance` | 恢复新入口 |
| POST | `/api/sample/site-switch/checkpoint` | 结束切换并回查历史与样区执行 |
| POST | `/api/sample/sample-forms` | 提交采样单；`legacy_form_code` 落到原单做应急受理 |
| GET | `/api/sample/sample-forms/{单号}/result` | 新旧入口读同一张单和实际观察数量 |
| POST | `/api/sample/sample-forms/{单号}/confirm` | 用原采样单确认结果，不产生第二次执行 |
| POST | `/api/sample/site-credentials` | 提交接续凭据（经栖息地调查核对，一个样区只留一份成功凭据） |
| POST | `/api/sample/site-credentials/{凭据}/settle` | 处理冲突/待处理凭据；已有实际成果时不得改成果 |
| POST | `/api/sample/sample-sites/{样区}/execute` | 按有效凭据执行样区普查 |
| GET | `/api/sample/sample-sites/{样区}/work` | 样区实际工作：谁可继续、无有效凭据的原申请如何处理 |

演练脚本：`backend/.venv/bin/python -m unittest discover -s backend/tests -v`。

