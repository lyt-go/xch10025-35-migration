"""样区切换与接续资格演练（服务层，不依赖 HTTP 客户端）。

运行：backend/.venv/bin/python -m unittest discover -s backend/tests -v
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault(
    "WORKBENCH_DB", str(Path(tempfile.mkdtemp()) / "sample_site_tests.sqlite3"))

from app.services import sample_site as ss  # noqa: E402


class SampleSiteTestCase(unittest.TestCase):
    def setUp(self) -> None:
        ss.reset_state({"variant": "initial"})

    # ── 迁移与存量查询 ──
    def test_legacy_migration_keeps_whole_area_count(self) -> None:
        result = ss.migrate_legacy_areas()
        self.assertTrue(result["ok"])
        self.assertEqual(result["sites"], ["S1", "S2"])
        self.assertFalse(result["auto_assigned"])
        self.assertEqual(result["total_legacy_individuals"], 18)

        legacy = ss.legacy_areas({})
        self.assertEqual(len(legacy["items"]), 1)
        self.assertEqual(legacy["total_individuals"], 18)
        self.assertFalse(legacy["auto_assigned_to_sites"])
        self.assertEqual(legacy["items"][0]["普查区域"], "南滩")
        self.assertEqual(legacy["items"][0]["样区编号"], "")

        # 迁移跑两次也不会把 18 只复制成 36 只。
        ss.migrate_legacy_areas()
        self.assertEqual(ss.legacy_areas({})["total_individuals"], 18)

    # ── 冲突：乙有核验合格凭据，甲已在旧入口获准并实际采样 7 只 ──
    def test_conflict_keeps_single_successful_credential(self) -> None:
        ss.migrate_legacy_areas()
        # 乙先在新入口提交核验合格的接续凭据。
        credential = ss.submit_credential({
            "site_code": "S1", "holder": "乙", "habitat_survey_id": 8,
            "continuation_of_form": "SF-S1-001",
        })
        self.assertFalse(credential["ok"])
        self.assertEqual(credential["credential_status"], "冲突待处理")

        # 切换中断，旧入口按应急安排受理甲的实际采样。
        ss.switch_sites({"fail": True})
        receipt = ss.submit_form({
            "entrance": "old", "applicant": "甲", "legacy_form_code": "SF-S1-001",
            "emergency": "sampling_receipt", "observed_count": 7, "section": "北段",
        })
        self.assertTrue(receipt["ok"])
        self.assertEqual(receipt["form"]["observed_count"], 7)

        # 恢复新入口后，新入口看到同一张单和实际观察的 7 只。
        ss.switch_sites({"retry": True})
        ss.restore_entrance({})
        self.assertEqual(ss.read_form_result("SF-S1-001")["observed_count"], 7)

        # 乙的接续不能造成第二次执行，也不能改成乙的成果。
        execute = ss.execute_site("S1", {"holder": "乙", "observed_count": 9})
        self.assertTrue(execute["ok"])
        self.assertTrue(execute["idempotent"])
        self.assertEqual(execute["execution"]["observed_count"], 7)
        self.assertEqual(execute["execution"]["holder"], "甲")

        confirm = ss.confirm_results("SF-S1-001", {})
        self.assertTrue(confirm["ok"])
        self.assertEqual(confirm["census"]["目击数量"], 7)
        self.assertEqual(confirm["census"]["样区编号"], "S1")
        self.assertEqual(confirm["census"]["采样单号"], "SF-S1-001")

        # 第二次确认 / 第二次执行都不产生新执行。
        self.assertTrue(ss.confirm_results("SF-S1-001", {})["idempotent"])
        self.assertTrue(ss.execute_site("S1", {"holder": "甲", "observed_count": 7})["idempotent"])
        executions = [
            row for row in ss.store.rows("site_executions")
            if row["site_code"] == "S1"
        ]
        self.assertEqual(len([r for r in executions if r["state"] != "draft"]), 1)

        # 样区实际工作可回查谁继续、谁还没有有效凭据。
        work = ss.site_work("S1")
        self.assertEqual(work["effective_credential"]["holder"], "甲")
        self.assertEqual(len(work["conflicts"]), 1)
        self.assertEqual(work["conflicts"][0]["holder"], "乙")
        self.assertTrue(
            any("保留原申请" in step["advice"] for step in work["next_steps"]))

        # 结束切换后历史与凭据可回查，旧区总数仍是 18。
        checkpoint = ss.checkpoint({})
        self.assertEqual(checkpoint["legacy_census_total"], 18)
        self.assertTrue(checkpoint["legacy_total_unchanged"])
        self.assertEqual(checkpoint["site_execution_counts"]["S1"], 1)
        self.assertEqual(ss.legacy_areas({})["total_individuals"], 18)
        self.assertTrue(ss.get_credential("CRED-S1-2")["item"])

    # ── 切换中断时旧入口只收预约，乙可继续合规执行 ──
    def test_reservation_only_leaves_credential_free_for_b(self) -> None:
        ss.migrate_legacy_areas()
        ss.switch_sites({"fail": True})
        reservation = ss.submit_form({
            "entrance": "old", "applicant": "甲", "legacy_form_code": "SF-S1-001",
            "emergency": "reservation",
        })
        self.assertTrue(reservation["ok"])
        self.assertEqual(reservation["form"]["form_status"], "预约已登记")
        self.assertIsNone(reservation["form"]["observed_count"])

        credential = ss.submit_credential({
            "site_code": "S1", "holder": "乙", "habitat_survey_id": 8,
            "continuation_of_form": "SF-S1-001",
        })
        self.assertTrue(credential["ok"])
        self.assertEqual(credential["credential_status"], "有效")

        ss.switch_sites({"retry": True})
        ss.restore_entrance({})
        executed = ss.execute_site("S1", {"holder": "乙", "observed_count": 9})
        self.assertTrue(executed["ok"])
        self.assertEqual(executed["execution"]["holder"], "乙")
        self.assertEqual(executed["execution"]["observed_count"], 9)

        work = ss.site_work("S1")
        self.assertEqual(work["effective_credential"]["holder"], "乙")
        self.assertTrue(
            any("只收下预约" in step["advice"] for step in work["next_steps"]))
        self.assertEqual(ss.legacy_areas({})["total_individuals"], 18)

    # ── 同名“南滩”S2 采样单不能顺便接到 S1 ──
    def test_same_name_form_resolves_by_habitat_not_to_s1(self) -> None:
        ss.switch_sites({})
        ss.restore_entrance({})
        created = ss.submit_form({
            "entrance": "new", "form_code": "SF-S2-001", "applicant": "甲",
            "old_area": "南滩", "site_code": "S2", "habitat_survey_id": 9,
        })
        self.assertTrue(created["ok"])
        self.assertEqual(created["form"]["site_code"], "S2")
        self.assertEqual(created["form"]["habitat_area"], "南滩S2南段")

        # 拿 S2 的单去接 S1：拒绝。
        mismatch = ss.submit_form({
            "entrance": "old", "applicant": "甲", "legacy_form_code": "SF-S2-001",
            "emergency": "sampling_receipt", "observed_count": 3, "site_code": "S1",
        })
        self.assertFalse(mismatch["ok"])
        self.assertIn("不能接到样区S1", mismatch["message"])

        # 只给旧区域文本“南滩”时无法自动判定，必须由栖息地核对到唯一现场。
        ambiguous = ss.submit_form({
            "entrance": "new", "form_code": "SF-AMB", "applicant": "甲",
            "old_area": "南滩",
        })
        self.assertFalse(ambiguous["ok"])
        self.assertIn("同时对应", ambiguous["message"])

        by_habitat = ss.submit_form({
            "entrance": "new", "form_code": "SF-S2-002", "applicant": "甲",
            "old_area": "南滩", "habitat_survey_id": 9,
        })
        self.assertTrue(by_habitat["ok"])
        self.assertEqual(by_habitat["form"]["site_code"], "S2")

        # S2 的单没有被接到 S1；S1 名下只有切换前核准的原始采样单。
        self.assertEqual(
            [form["form_code"] for form in ss.site_work("S1")["forms"]],
            ["SF-S1-001"],
        )
        self.assertEqual(
            [form["form_code"] for form in ss.site_work("S2")["forms"]],
            ["SF-S2-001", "SF-S2-002"],
        )


if __name__ == "__main__":
    unittest.main()
