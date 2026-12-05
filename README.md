# 海洋牧场监测管理平台

养殖企业登记养殖区、记录水质检测与投喂数据，追踪鱼苗投放到收获的全周期。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/views/RetestWorkbenchView.vue 低氧复测工作台专项页面
│   ├── src/api/retest-service.ts        低氧复测工作台接口封装
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/retest.py    低氧复测工作台专用接口（先于 resource 注册）
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/low_oxygen_retest.py 复测发单/领单/交接/销单规则
│   ├── app/services/base.py     共享服务骨架
│   ├── app/store.py          内存/SQLite 数据仓库与种子合并
│   ├── tests/test_api.py     原有 22 条跨模块测试
│   └── tests/test_retest_workbench.py  低氧复测 E7 场景 17 条测试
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
| 养殖区登记 | `aquafarm` | 养殖区 | 海域编号、养殖品种、投放密度 |
| 水质检测 | `water_test` | 水质记录 | 监测点位、pH值、溶解氧 |
| 投喂记录 | `feed_log` | 投喂批次 | 饲料类型、投喂量、投喂时间 |
| 鱼苗投放 | `fry_batch` | 鱼苗批次 | 鱼苗品种、投放数量、来源苗场 |
| 收获批次 | `harvest` | 收获批次 | 收获日期、养殖区、出塘规格 |
| 设备维护 | `equip_maint` | 养殖设备 | 设备名称、安装位置、型号 |
| 疫病防治 | `disease_ctrl` | 防治记录 | 养殖区、病症描述、用药名称 |
| 环境观测 | `env_observe` | 环境数据 | 观测日期、气温、海风等级 |
| 人员排班 | `schedule` | 值班记录 | 值班日期、值班人员、负责区域 |
| 销售合同 | `sale_contract` | 销售合同 | 合同编号、收购商、品种 |
| 船只调度 | `ship_schedule` | 作业船只 | 船名、船号、作业类型 |
| 环境评估 | `env_assess` | 评估报告 | 评估日期、评估区域、评估指标 |
| 溯源链 | `trace_link` | 溯源码 | 产品批次、溯源码、养殖区 |
| 巡塘记录 | `patrol` | 巡塘日志 | 巡塘日期、巡塘区域、异常现象 |
| 饲料采购 | `feed_purchase` | 采购记录 | 采购日期、供应商、饲料类型 |
| 质量检测 | `quality` | 质检报告 | 检测日期、检测批次、检测项目 |
| 证照管理 | `certificate` | 资质证照 | 证照名称、发证机关、有效期 |
| 亲本管理 | `parent_fish` | 亲本档案 | 亲本编号、品种、来源 |
| 成本核算 | `cost_calc` | 成本科目 | 科目名称、费用类型、金额 |
| 合规检查 | `audit_check` | 检查记录 | 检查日期、检查部门、检查内容 |

## 低氧复测工作台（新增专项视图）

水质检测能自动标出低氧异常，但原先没有安排复测的页面。新增的**低氧复测工作台**把
“水质异常样本 → 发起复测 → 巡塘领单 → 离线回执回传 → 岸上接手 → 现场结果登记 → 班末回执销单”
串成一条按**同一个复测单号**闭环的链路。

- 前端入口：左侧导航「低氧复测工作台」，路由 `/low_oxygen_retest`
  （`frontend/src/views/RetestWorkbenchView.vue`，独立视图，优先于通用 `/:moduleKey` 路由）；
  水质检测页右上角也有「低氧复测工作台」跳转按钮。
- 后端领域服务：`backend/app/services/low_oxygen_retest.py`
  （`LowOxygenRetestService` + 复测人员名册 `RetestStaffService`），
  专用路由 `backend/app/routers/retest.py`（前缀 `/api/retest`，在通用资源路由之前注册）。
- 数据模块：`low_oxygen_retest`（复测单聚合，含领单/回执/接手/结果/关闭/事件流水）、
  `retest_staff`（巡塘员与合格岸上采样员名册）；种子场景在 `app/seed.py`。
- 专项测试：`backend/tests/test_retest_workbench.py`（17 条用例，覆盖下述全部硬规则）。

### 预置 E7 场景（2026-12-05 早班）

| 数据 | 内容 |
| --- | --- |
| 06:20 异常样本 | 水质记录 `water_test#6`，点位「东区E7」，溶解氧 `2.6mg/L`（< 5.0 阈值） |
| 06:15 迟到补录 | 水质记录 `water_test#7`，同点位 E7，溶解氧 `6.4mg/L` 正常，标记「迟到补录」 |
| 07:00 复测单 | `FC20261205-E7-0700`，来源样本 #6，已同步巡塘领单清单 |
| 原领单人 | 黄志强（巡塘员），已在船上**离线签领** E7 附加复测；回执编号、实办时间、取样状态初始未回传 |
| 岸上接手 | 周洋（合格采样员，资质 `SC-SAMPLE-2025-0317`），已有一条「申请中」接手申请 |
| 干扰记录 | 巡塘 `patrol#6`：东区 E8 另一点 `3.8mg/L`，挂 E8 自己的单号 `FC20261205-E8-0700`；`patrol#7`：东区 E7 同区域无单号例行巡塘 |

### 接口（均返回 `{ ok, message, ... }`，业务拒绝为 HTTP 200 + `ok:false`）

| 方法与路径 | 作用 |
| --- | --- |
| `GET /api/retest/workbench?date=2026-12-05` | 首屏聚合：待办样本、全部当日样本、复测时段、复测单、领单清单、合格采样员、统计 |
| `GET /api/retest/samples` / `/slots` / `/claim-list` / `/orders` | 分区数据 |
| `GET /api/retest/orders/{order_no}` | 复测单详情 + 当前可提交人判定 |
| `GET /api/retest/orders/{order_no}/who-can-submit` | 按同一 E7 单号查询**现在谁可提交 3.8mg/L** |
| `POST /api/retest/dispatch` | 选样发单；body 为 `{sample_id, slot}` 或 `{items:[{sample_id,slot}]}`，支持 `client_token` |
| `POST /api/retest/orders/{order_no}/claim` | 巡塘领单（重复领取返回原单） |
| `POST /api/retest/orders/{order_no}/takeover-apply` | 岸上合格采样员申请接手（兼容 `/takeover/apply`） |
| `POST /api/retest/orders/{order_no}/receipt` | 上传原签领回执编号、实办时间、`实际取样状态`（未取样/已取样）、`已交还` |
| `POST /api/retest/orders/{order_no}/handover` | 登记原签领人交还 |
| `POST /api/retest/orders/{order_no}/takeover-approve` | 值班员核验后确认交接（同样过闸门） |
| `POST /api/retest/orders/{order_no}/result` | 按单号登记现场结果（`现场溶解氧:"3.8mg/L"`、`实测点位`、`提交人`），自动写巡塘记录与现场回执 |
| `POST /api/retest/orders/{order_no}/close` | 班末凭本单本点位现场回执关闭 |

同一套动作也可走仓库统一通道：`POST /api/low_oxygen_retest/{id}/actions`，
body `{"action":"上传原签领回执","data":{...}}`（动作名支持「领取复测单 / 申请接手 /
上传签领回执 / 确认交还 / 确认接手 / 提交现场结果 / 班末关闭」）；
`POST /api/low_oxygen_retest` 传 `{"values":{"来源样本id":6,"复测时段":"07:00"}}` 同样幂等发单。

### 必须成立的业务规则（测试均有断言）

1. **选样不串样**：工作台列出点位、采样时间、低氧读数；只有低氧异常且未发单的样本可勾选；
   06:15 的正常补录样本标记为补录且不可发起，不能顶替 06:20 的 E7 异常。
2. **发单幂等**：复测单号与来源样本一一绑定（格式 `FC{日期}-{点位编码}-{HHmm}`）；
   点击发起后断线重试、重复提交或带同一 `client_token` 重试，都只返回同一个原单号，不建第二单。
3. **领单有经办人**：发单同步巡塘领单清单；E7 的 07:00 任务已被黄志强离线领走，
   复测单始终有明确经办人；同一区域已有例行巡塘不会让复测显示完成。
4. **交接双闸门**：岸上先申请接手；回传回执与实际取样状态后——
   - 原人**未取样 + 已收到交还** → 改派岸上合格采样员，查询结果授权人为岸上采样员；
   - 原人**已取样** → 授权人始终是原领单人，改派/岸上提交一律拒绝，杜绝重复取样；
   - 条件不齐时默认船上原人继续。
5. **按单号登记与销单**：现场 3.8mg/L 以 `复测单号` 写入巡塘记录并生成现场回执；
   提交人必须等于当前授权经办人，实测点位必须与复测单点位一致；
   班末关闭只认本单本点位的回执——E8 另一点的 3.8mg/L（不同单号/回执）和 E7 无单号例行巡塘
   都不能销单，串用 E8 回执编号也会被拒绝。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
