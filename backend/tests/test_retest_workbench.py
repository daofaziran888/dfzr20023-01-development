"""低氧复测工作台业务链路测试 —— 覆盖 E7 场景的全部硬规则。

运行：
    cd backend && .venv/bin/python -m unittest tests.test_retest_workbench -v
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

E7 = "FC20261205-E7-0700"
E8_DISTRACTOR_ORDER = "FC20261205-E8-0700"


class RetestScenarioBase(unittest.TestCase):
    """每个测试类使用独立临时库；每个用例前重新播种，保证场景可重复。"""

    client: TestClient
    db_path: str
    _env_patch = None

    @classmethod
    def setUpClass(cls):
        cls.tempdir = tempfile.TemporaryDirectory()
        cls.db_path = str(Path(cls.tempdir.name) / "retest-workbench.sqlite3")
        cls._env_patch = patch.dict(os.environ, {"WORKBENCH_DB": cls.db_path})
        cls._env_patch.start()
        from app.main import app
        from app.store import store

        store.__init__()  # 指向临时库并写入全部种子
        cls.store = store
        cls.app = app
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        if cls._env_patch is not None:
            cls._env_patch.stop()
        # 把全局 Store 单例恢复到环境默认库，避免同一进程内后续测试拿到已清理的临时路径。
        try:
            cls.store.__init__()
        except Exception:
            pass
        cls.tempdir.cleanup()

    def reset_seed(self) -> None:
        path = Path(self.db_path)
        if path.exists():
            path.unlink()
        self.store.__init__()

    def get_order(self, order_no: str) -> dict:
        resp = self.client.get(f"/api/retest/orders/{order_no}")
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()["order"]

    def eligibility(self, order_no: str) -> dict:
        resp = self.client.get(f"/api/retest/orders/{order_no}/who-can-submit")
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()

    def post(self, path: str, body: dict | None = None) -> dict:
        resp = self.client.post(path, json=body or {})
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()


class WorkbenchSeedTests(RetestScenarioBase):
    def setUp(self):
        self.reset_seed()

    def test_01_workbench_lists_pending_samples_and_slots(self):
        wb = self.client.get("/api/retest/workbench").json()
        self.assertTrue(wb["ok"])
        self.assertEqual(wb["date"], "2026-12-05")
        # 两个尚未发单的低氧样本：E9 06:40 与 F2 06:50
        pending_ids = {s["sample_id"] for s in wb["pending_samples"]}
        self.assertEqual(pending_ids, {8, 9})
        e9 = next(s for s in wb["pending_samples"] if s["sample_id"] == 8)
        self.assertIn("E9", e9["点位"])
        self.assertEqual(e9["采样时间"], "2026-12-05 06:40")
        self.assertEqual(e9["低氧读数"], "3.3mg/L")
        self.assertTrue(e9["abnormal"])
        # 时段列表包含 07:00，且 E7 已占用一个
        times = {s["time"]: s for s in wb["slots"]}
        self.assertIn("07:00", times)
        self.assertGreaterEqual(times["07:00"]["dispatched"], 1)

    def test_02_e7_0620_anomaly_linked_while_0615_normal_supplement_is_not(self):
        wb = self.client.get("/api/retest/workbench").json()
        by_id = {s["sample_id"]: s for s in wb["sample_records"]}
        e7_0620 = by_id[6]
        self.assertEqual(e7_0620["采样时间"], "2026-12-05 06:20")
        self.assertEqual(e7_0620["低氧读数"], "2.6mg/L")
        self.assertTrue(e7_0620["abnormal"])
        self.assertEqual(e7_0620["linked_order_no"], E7)
        self.assertFalse(e7_0620["selectable"])
        # 迟到的 06:15 补录样本正常，且被标记为补录、不可发起
        supp = by_id[7]
        self.assertEqual(supp["采样时间"], "2026-12-05 06:15")
        self.assertEqual(supp["低氧读数"], "6.4mg/L")
        self.assertFalse(supp["abnormal"])
        self.assertTrue(supp["supplement"])
        self.assertFalse(supp["selectable"])
        self.assertIsNone(supp["linked_order_no"])

    def test_03_e7_order_has_clear_offline_handler_and_pending_receipt(self):
        order = self.get_order(E7)
        self.assertEqual(order["status"], "已领取")
        self.assertEqual(order["点位"], "东区E7")
        self.assertEqual(order["来源样本id"], 6)
        self.assertEqual(order["handler"], "黄志强")
        claim = order["claim"]
        self.assertEqual(claim["领单人"], "黄志强")
        self.assertEqual(claim["领单方式"], "离线签领")
        self.assertEqual(claim["签领回执编号"], "")  # 回执编号尚未传回
        self.assertEqual(claim["实际取样状态"], "")
        # 领单清单同步可见，且有明确经办人
        claim_list = self.client.get("/api/retest/claim-list").json()["items"]
        e7_claim = next(x for x in claim_list if x["复测单号"] == E7)
        self.assertEqual(e7_claim["领单人"], "黄志强")
        self.assertEqual(e7_claim["领单状态"], "已领取")
        # 岸上合格采样员在册且已有申请
        wb = self.client.get("/api/retest/workbench").json()
        samplers = {s["姓名"]: s for s in wb["qualified_samplers"]}
        self.assertIn("周洋", samplers)
        self.assertEqual(samplers["周洋"]["资质编号"], "SC-SAMPLE-2025-0317")
        app = order["takeover_applications"][0]
        self.assertEqual(app["申请人"], "周洋")
        self.assertEqual(app["状态"], "申请中")

    def test_04_distractor_patrol_records_present(self):
        data = self.client.get("/api/patrol?size=200").json()
        rows = data["items"]
        e8 = next(r for r in rows if r.get("复测单号") == E8_DISTRACTOR_ORDER)
        self.assertEqual(e8["巡塘区域"], "东区E8")
        self.assertEqual(e8["现场溶解氧"], "3.8mg/L")
        self.assertEqual(e8["现场回执编号"], "HC-20261205-E8-001")
        routine_e7 = next(r for r in rows if r.get("巡塘区域") == "东区E7" and not r.get("复测单号"))
        self.assertEqual(routine_e7["巡塘员"], "黄志强")


class DispatchIdempotencyTests(RetestScenarioBase):
    def setUp(self):
        self.reset_seed()

    def test_05_dispatch_creates_order_and_syncs_claim_list(self):
        res = self.post("/api/retest/dispatch", {"sample_id": 8, "slot": "07:30"})
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["created"])
        self.assertEqual(res["order_no"], "FC20261205-E9-0730")
        order = self.get_order("FC20261205-E9-0730")
        self.assertEqual(order["status"], "待领取")
        self.assertIsNone(order["handler"])
        self.assertEqual(order["claim"]["状态"], "待领取")
        claim_list = self.client.get("/api/retest/claim-list").json()["items"]
        task = next(x for x in claim_list if x["复测单号"] == "FC20261205-E9-0730")
        self.assertEqual(task["领单状态"], "待领取")
        # 样本在工作台变为已关联，不再出现在待办
        wb = self.client.get("/api/retest/workbench").json()
        self.assertNotIn(8, {s["sample_id"] for s in wb["pending_samples"]})

    def test_06_dispatch_retry_after_disconnect_returns_same_order(self):
        body = {"sample_id": 9, "slot": "08:00", "client_token": "retry-token-1"}
        first = self.post("/api/retest/dispatch", body)
        self.assertTrue(first["created"])
        no = first["order_no"]
        # 模拟断线后重开同一笔复测：同样请求（含同一幂等键）重试多次
        for _ in range(3):
            again = self.post("/api/retest/dispatch", body)
            self.assertTrue(again["ok"])
            self.assertFalse(again["created"])
            self.assertEqual(again["order_no"], no)
        # 不带 token 的纯样本级重试也必须回到原单
        again = self.post("/api/retest/dispatch", {"sample_id": 9, "slot": "08:00"})
        self.assertEqual(again["order_no"], no)
        orders = self.client.get("/api/retest/orders").json()["items"]
        self.assertEqual(sum(1 for o in orders if o.get("来源样本id") == 9), 1)

    def test_07_late_normal_supplement_cannot_be_dispatched(self):
        res = self.post("/api/retest/dispatch", {"sample_id": 7, "slot": "07:00"})
        self.assertFalse(res["ok"])
        self.assertIn("补录", res["message"])
        orders = self.client.get("/api/retest/orders").json()["items"]
        self.assertFalse(any(o.get("来源样本id") == 7 for o in orders))

    def test_08_redispatch_e7_0620_returns_seeded_original_order(self):
        res = self.post("/api/retest/dispatch", {"sample_id": 6, "slot": "07:00"})
        self.assertTrue(res["ok"])
        self.assertFalse(res["created"])
        self.assertEqual(res["order_no"], E7)

    def test_09_generic_resource_create_and_action_channel(self):
        # 通用资源路由创建复测单（values 传来源样本）
        resp = self.client.post("/api/low_oxygen_retest", json={
            "values": {"来源样本id": 9, "复测时段": "08:00"}
        })
        data = resp.json()
        self.assertTrue(data["ok"], data)
        no = data["entry"]["复测单号"]
        self.assertEqual(no, "FC20261205-F2-0800")
        # 重复创建幂等
        resp2 = self.client.post("/api/low_oxygen_retest", json={
            "values": {"来源样本id": 9, "复测时段": "08:00"}
        })
        self.assertEqual(resp2.json()["entry"]["复测单号"], no)
        order_id = data["entry"]["id"]
        # 通用动作通道领单（结构化 data）
        act = self.client.post(
            f"/api/low_oxygen_retest/{order_id}/actions",
            json={"action": "领取复测单", "data": {"领单人": "刘大勇"}},
        ).json()
        self.assertTrue(act["ok"], act)
        self.assertEqual(act["entry"]["handler"], "刘大勇")
        # 他人不能改领
        act2 = self.client.post(
            f"/api/low_oxygen_retest/{order_id}/actions",
            json={"action": "领取复测单", "data": {"领单人": "陈永发"}},
        ).json()
        self.assertFalse(act2["ok"])
        self.assertIn("刘大勇", act2["message"])

    def test_10_claim_seeded_e7_is_idempotent_and_blocks_other_claimer(self):
        ok = self.post(f"/api/retest/orders/{E7}/claim", {})
        self.assertTrue(ok["ok"])
        self.assertIn("黄志强", ok["message"])
        conflict = self.post(f"/api/retest/orders/{E7}/claim", {"claimer": "周洋"})
        self.assertFalse(conflict["ok"])
        self.assertIn("已由 黄志强 领取", conflict["message"])


class TransferToShoreBranchTests(RetestScenarioBase):
    """规定顺序：岸上申请接手 -> 上传原回执与取样状态（未取样+交还）-> 查谁可提交 -> 岸上提交 3.8 -> 销单。"""

    def setUp(self):
        self.reset_seed()

    def test_11_full_transfer_branch_shore_submits_38_and_closes(self):
        # 1) 岸上合格采样员先申请接手（种子已有一条申请，重复申请按原申请返回）
        apply_res = self.post(f"/api/retest/orders/{E7}/takeover-apply", {
            "申请人": "周洋", "资质编号": "SC-SAMPLE-2025-0317",
            "申请原因": "岸上接手 E7 复测",
        })
        self.assertTrue(apply_res["ok"], apply_res)

        # 回执未回传前，仍由船上原人继续
        elig0 = self.eligibility(E7)
        self.assertEqual(elig0["authorized_submitter"]["name"], "黄志强")
        self.assertFalse(elig0["can_shore_submit"])

        # 2) 上传原签领回执 + 实际取样状态：原人未取样，且确认交还
        receipt = self.post(f"/api/retest/orders/{E7}/receipt", {
            "回执编号": "QZ-E7-20261205-0658",
            "实办时间": "2026-12-05 07:12",
            "实际取样状态": "未取样",
            "已交还": True,
        })
        self.assertTrue(receipt["ok"], receipt)
        self.assertIn("周洋", receipt["message"])

        # 3) 按同一个 E7 复测单查询当前可提交人 -> 岸上采样员周洋
        elig = self.eligibility(E7)
        self.assertEqual(elig["sampling_status"], "未取样")
        self.assertTrue(elig["handed_over"])
        self.assertTrue(elig["transfer_allowed"] or elig["order_status"] == "已改派")
        self.assertEqual(elig["authorized_submitter"]["name"], "周洋")
        self.assertTrue(elig["can_shore_submit"])
        order = self.get_order(E7)
        self.assertEqual(order["status"], "已改派")
        self.assertEqual(order["handler"], "周洋")
        self.assertEqual(order["transfer"]["from"], "黄志强")

        # 4) 周洋按本单提交现场 3.8mg/L（点位必须是 E7）
        result = self.post(f"/api/retest/orders/{E7}/result", {
            "现场溶解氧": "3.8mg/L",
            "实测点位": "东区E7",
            "提交人": "周洋",
        })
        self.assertTrue(result["ok"], result)
        patrol_id = result["order"]["result"]["巡塘记录id"]
        receipt_no = result["order"]["result"]["回执编号"]
        self.assertIn("HC-20261205-E7-", receipt_no)

        # 巡塘记录按复测单号登记
        patrol = self.client.get("/api/patrol?size=200").json()["items"]
        linked = [r for r in patrol if r.get("复测单号") == E7]
        self.assertEqual(len(linked), 1)
        prow = linked[0]
        self.assertEqual(prow["现场溶解氧"], "3.8mg/L")
        self.assertEqual(prow["巡塘区域"], "东区E7")
        self.assertEqual(prow["巡塘员"], "周洋")
        self.assertEqual(prow["id"], patrol_id)
        # E8 的 3.8 干扰记录仍然挂在 E8 单上，没有被用来销 E7
        e8 = next(r for r in patrol if r.get("复测单号") == E8_DISTRACTOR_ORDER)
        self.assertEqual(e8["现场回执编号"], "HC-20261205-E8-001")

        # 提交后授权人不变（周洋），重复提交返回原回执
        dup = self.post(f"/api/retest/orders/{E7}/result", {"现场溶解氧": "3.8"})
        self.assertTrue(dup["ok"])
        self.assertIn(receipt_no, dup["message"])

        # 5) 班末凭本单现场回执关闭
        close = self.post(f"/api/retest/orders/{E7}/close", {"关闭人": "班末值班员·林岚"})
        self.assertTrue(close["ok"], close)
        closed = self.get_order(E7)
        self.assertEqual(closed["status"], "已关闭")
        self.assertFalse(closed["pending"])
        self.assertEqual(closed["close"]["依据回执"], receipt_no)
        # 重复关闭幂等
        again = self.post(f"/api/retest/orders/{E7}/close", {})
        self.assertTrue(again["ok"])
        self.assertIn("已关闭", again["message"])

    def test_12_handover_without_not_sampled_gate_does_not_transfer(self):
        # 只交还但没有“未取样”状态 -> 不能改派
        self.post(f"/api/retest/orders/{E7}/handover", {"说明": "口头交还"})
        elig = self.eligibility(E7)
        self.assertEqual(elig["authorized_submitter"]["name"], "黄志强")
        self.assertFalse(elig["can_shore_submit"])
        approve = self.post(f"/api/retest/orders/{E7}/takeover-approve", {})
        self.assertFalse(approve["ok"])
        self.assertIn("实际取样状态", approve["message"])


class OriginalSampledBranchTests(RetestScenarioBase):
    """原人已经取到样：禁止改派，岸上不能重复取样，只能由原人提交并销单。"""

    def setUp(self):
        self.reset_seed()

    def test_13_original_sampled_blocks_shore_and_original_submits(self):
        # 回传回执：原人已取样
        receipt = self.post(f"/api/retest/orders/{E7}/receipt", {
            "回执编号": "QZ-E7-20261205-0709",
            "实办时间": "2026-12-05 07:09",
            "实际取样状态": "已取样",
            "取样时间": "2026-12-05 07:02",
        })
        self.assertTrue(receipt["ok"], receipt)
        self.assertIn("已取到样", receipt["message"])

        elig = self.eligibility(E7)
        self.assertEqual(elig["sampling_status"], "已取样")
        self.assertFalse(elig["transfer_allowed"])
        self.assertFalse(elig["can_shore_submit"])
        self.assertTrue(elig["can_original_submit"])
        self.assertEqual(elig["authorized_submitter"]["name"], "黄志强")

        # 值班员强推交接必须被拒
        approve = self.post(f"/api/retest/orders/{E7}/takeover-approve", {})
        self.assertFalse(approve["ok"])
        self.assertIn("重复取样", approve["message"])
        # 岸上采样员试图提交 3.8 必须被拒
        shore_result = self.post(f"/api/retest/orders/{E7}/result", {
            "现场溶解氧": "3.8mg/L", "提交人": "周洋",
        })
        self.assertFalse(shore_result["ok"])
        self.assertIn("黄志强", shore_result["message"])
        # 改派申请仍然只是申请中，经办人没有变成周洋
        order = self.get_order(E7)
        self.assertEqual(order["handler"], "黄志强")
        self.assertIsNone(order["transfer"])

        # 原人按同一 E7 单提交现场 3.8
        result = self.post(f"/api/retest/orders/{E7}/result", {
            "现场溶解氧": "3.8", "提交人": "黄志强",
        })
        self.assertTrue(result["ok"], result)
        # 只有一条 E7 巡塘记录，不存在岸上重复取样
        patrol = self.client.get("/api/patrol?size=200").json()["items"]
        e7_rows = [r for r in patrol if r.get("复测单号") == E7]
        self.assertEqual(len(e7_rows), 1)
        self.assertEqual(e7_rows[0]["巡塘员"], "黄志强")

        # 凭本单回执关闭
        close = self.post(f"/api/retest/orders/{E7}/close", {})
        self.assertTrue(close["ok"], close)
        self.assertEqual(self.get_order(E7)["status"], "已关闭")

    def test_14_close_rejected_without_own_on_site_receipt(self):
        # 初始 E7 只有离线签领与同区域例行巡塘、E8 另有 3.8，都不能销单
        close = self.post(f"/api/retest/orders/{E7}/close", {})
        self.assertFalse(close["ok"])
        self.assertIn("现场回执", close["message"])
        # 拿 E8 的回执编号来串单也不行（本单甚至还没有结果）
        close_e8 = self.post(f"/api/retest/orders/{E7}/close", {
            "回执编号": "HC-20261205-E8-001",
        })
        self.assertFalse(close_e8["ok"])
        self.assertEqual(self.get_order(E7)["status"], "已领取")

    def test_15_wrong_point_reading_cannot_register_to_e7(self):
        # 新发一张 E9 单并由刘大勇领取
        dispatch = self.post("/api/retest/dispatch", {"sample_id": 8, "slot": "07:30"})
        no = dispatch["order_no"]
        claim = self.post(f"/api/retest/orders/{no}/claim", {"claimer": "刘大勇"})
        self.assertTrue(claim["ok"], claim)
        # 试图把东区 E8 的 3.8 登记到 E9 单
        wrong = self.post(f"/api/retest/orders/{no}/result", {
            "现场溶解氧": "3.8mg/L", "实测点位": "东区E8", "提交人": "刘大勇",
        })
        self.assertFalse(wrong["ok"])
        self.assertIn("点位", wrong["message"])
        # 正确点位可以登记
        ok = self.post(f"/api/retest/orders/{no}/result", {
            "现场溶解氧": "3.8mg/L", "实测点位": "东区E9", "提交人": "刘大勇",
        })
        self.assertTrue(ok["ok"], ok)

    def test_16_same_area_routine_patrol_does_not_complete_retest(self):
        wb = self.client.get("/api/retest/workbench").json()
        e7 = next(o for o in wb["orders"] if o["复测单号"] == E7)
        self.assertNotEqual(e7["status"], "已关闭")
        self.assertEqual(wb["stats"]["closed_orders"], 0)
        self.assertEqual(wb["stats"]["claimed_orders"], 1)


class GenericActionFullFlowTests(RetestScenarioBase):
    """通过仓库统一的 /api/{module}/{id}/actions 中文动作通道走完整交接闭环。"""

    def setUp(self):
        self.reset_seed()

    def test_17_generic_actions_full_transfer_and_close(self):
        # E7 种子 id=1
        base = "/api/low_oxygen_retest/1/actions"
        r1 = self.client.post(base, json={
            "action": "上传原签领回执",
            "data": {
                "回执编号": "QZ-E7-20261205-0658",
                "实办时间": "2026-12-05 07:12",
                "实际取样状态": "未取样",
                "已交还": True,
            },
        }).json()
        self.assertTrue(r1["ok"], r1)
        self.assertEqual(r1["entry"]["status"], "已改派")
        self.assertEqual(r1["entry"]["handler"], "周洋")

        r2 = self.client.post(base, json={
            "action": "提交现场结果",
            "data": {"现场溶解氧": "3.8mg/L"},
        }).json()
        self.assertTrue(r2["ok"], r2)
        self.assertEqual(r2["entry"]["result"]["提交人"], "周洋")
        self.assertEqual(r2["entry"]["result"]["溶解氧"], "3.8mg/L")

        r3 = self.client.post(base, json={"action": "班末关闭", "data": {}}).json()
        self.assertTrue(r3["ok"], r3)
        self.assertEqual(r3["entry"]["status"], "已关闭")

        # 未知动作被拒绝
        r4 = self.client.post(base, json={"action": "不存在的动作"}).json()
        self.assertFalse(r4["ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
