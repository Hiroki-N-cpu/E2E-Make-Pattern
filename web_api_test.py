import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

import db
import expander
import loader
import main_routine
from web_api.app import create_app
from web_api.runner_manager import RunConflictError


class StubRunnerManager:
    """In-memory RunnerManager stub that records launch/cancel calls without spawning Chrome."""

    def __init__(self):
        self.active_run_id = None
        self.started_calls = []
        self.cancelled_calls = []

    def start_run(self, run_id, scenario_path, *, case_ids=None, only=None, db_url=None):
        if self.active_run_id is not None:
            raise RunConflictError(self.active_run_id)
        self.active_run_id = run_id
        self.started_calls.append(
            {
                "run_id": run_id,
                "scenario_path": Path(scenario_path),
                "case_ids": list(case_ids or []),
                "only": dict(only or {}),
                "db_url": db_url,
            }
        )

    def cancel_run(self, run_id, db_url=None):
        if self.active_run_id != run_id:
            return False
        self.cancelled_calls.append(run_id)
        self.active_run_id = None
        _, session_factory = db.init_db(db_url)
        with session_factory() as session:
            row = session.get(db.TestRun, run_id)
            if row is not None and row.status in ("running", "pending"):
                row.status = "cancelled"
                row.finished_at = db.utc_now()
                for cr in row.cases:
                    if cr.status in ("pending", "running"):
                        cr.status = "skipped"
                session.commit()
        return True


def _dispose_db_url(db_url: str) -> None:
    with db._CACHE_LOCK:
        engine = db._ENGINE_CACHE.pop(db_url, None)
        db._SESSION_FACTORY_CACHE.pop(db_url, None)
    if engine is not None:
        engine.dispose()


class TestWebApiAndRunner(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmpdir.name)
        self.db_url = f"sqlite:///{(self.tmp_path / 'test_runs.db').as_posix()}"
        self.artifacts_dir = self.tmp_path / "artifacts"
        self.stub_mgr = StubRunnerManager()
        self.app = create_app(
            workspace_dir=db.WORKSPACE_ROOT,
            database_url=self.db_url,
            artifacts_dir=self.artifacts_dir,
            runner_manager=self.stub_mgr,
        )
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close()
        _dispose_db_url(self.db_url)
        self._tmpdir.cleanup()

    def test_health_and_scenarios_endpoints(self):
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "ok")
        self.assertEqual(resp.json()["database"], "sqlite")

        scenarios_resp = self.client.get("/api/scenarios")
        self.assertEqual(scenarios_resp.status_code, 200)
        names = [s["name"] for s in scenarios_resp.json()]
        self.assertIn("v2_demo.yml", names)

        detail_resp = self.client.get("/api/scenarios/v2_demo.yml")
        self.assertEqual(detail_resp.status_code, 200)
        detail = detail_resp.json()
        self.assertEqual(len(detail["cases"]), 8)
        self.assertTrue(len(detail["setup_steps"]) >= 1)
        factors_by_label = {f["label"]: f["values"] for f in detail["factor_metadata"]}
        self.assertIn("flow", factors_by_label)
        self.assertIn("status", factors_by_label)
        self.assertIn("followup", factors_by_label)
        self.assertTrue(all(isinstance(v, list) and len(v) > 0 for v in factors_by_label.values()))
        self.assertTrue(len(detail["expectations_rules"]) >= 1)
        self.assertIn("flowchart TD", detail["mermaid_flow"])

        # Functions & Patterns and per-case trace checks
        funcs_by_name = {f["name"]: f for f in detail["functions"]}
        self.assertEqual(set(funcs_by_name.keys()), {"login", "bug_triage", "feature_triage", "follow_up"})
        self.assertEqual(funcs_by_name["login"]["used_in_sections"], ["Setup"])
        self.assertEqual(funcs_by_name["bug_triage"]["used_in_patterns"], ["ticket_flow"])
        self.assertEqual(funcs_by_name["bug_triage"]["case_indices"], [1, 2, 3, 4])
        self.assertEqual(funcs_by_name["follow_up"]["used_in_patterns"], ["optional_follow_up"])
        self.assertEqual(funcs_by_name["follow_up"]["case_indices"], [3, 4, 7, 8])

        pats_by_name = {p["name"]: p for p in detail["patterns"]}
        self.assertEqual(set(pats_by_name.keys()), {"ticket_flow", "optional_follow_up"})
        self.assertEqual(pats_by_name["ticket_flow"]["expansion_count"], 2)
        self.assertEqual(pats_by_name["ticket_flow"]["expansions"][0]["case_indices"], [1, 2, 3, 4])
        self.assertEqual(pats_by_name["ticket_flow"]["expansions"][1]["case_indices"], [5, 6, 7, 8])
        self.assertEqual(pats_by_name["optional_follow_up"]["expansions"][0]["case_indices"], [1, 2, 5, 6])
        self.assertEqual(pats_by_name["optional_follow_up"]["expansions"][1]["case_indices"], [3, 4, 7, 8])

        case1 = detail["cases"][0]
        self.assertEqual(case1["called_functions"], ["bug_triage"])
        self.assertEqual(
            case1["pattern_bindings"],
            [
                {
                    "pattern": "ticket_flow",
                    "label": "flow",
                    "expansion_index": 1,
                    "functions": ["bug_triage"],
                    "display": "bug_triage",
                },
                {
                    "pattern": "optional_follow_up",
                    "label": "followup",
                    "expansion_index": 1,
                    "functions": [],
                    "display": "(スキップ)",
                },
            ],
        )
        case3 = detail["cases"][2]
        self.assertEqual(case3["called_functions"], ["bug_triage", "follow_up"])

        # Unexpanded template structure checks (main_items / raw_yaml)
        main_items = detail["main_items"]
        self.assertEqual(len(main_items), 4)
        self.assertEqual(main_items[0]["kind"], "step")
        self.assertEqual(main_items[0]["step"]["action"], "call")
        self.assertEqual(main_items[0]["step"]["func"], "login")
        loop_item = main_items[3]
        self.assertEqual(loop_item["kind"], "loop")
        self.assertEqual(loop_item["label"], "issue_triage_loop")
        loop_steps = loop_item["steps"]
        select_step = next(s for s in loop_steps if s["action"] == "select")
        self.assertEqual(select_step["value"], ["新規", "進行中"])
        self.assertIn("新規 / 進行中", select_step["summary"])
        checkpoints = [s["target"] for s in loop_steps if s["action"] == "checkpoint"]
        self.assertEqual(checkpoints, ["after_create", "after_followup"])
        self.assertIn("Patterns:", detail["raw_yaml"])
        self.assertIn("Expectations:", detail["raw_yaml"])

        # Unknown & traversal paths must be rejected with 404
        self.assertEqual(self.client.get("/api/scenarios/nonexistent.yml").status_code, 404)
        self.assertEqual(self.client.get("/api/scenarios/..%2Fv2_demo.yml").status_code, 404)

    def test_create_filter_conflict_and_cancel_run(self):
        # 1. Start filtered run via --only
        create_resp = self.client.post(
            "/api/runs",
            json={"scenario": "v2_demo.yml", "only": {"flow": "bug_triage"}},
        )
        self.assertEqual(create_resp.status_code, 202)
        run_data = create_resp.json()
        run_id = run_data["id"]
        self.assertEqual(run_data["status"], "running")
        self.assertEqual(run_data["trigger"], "web")
        self.assertEqual(run_data["total_cases"], 4)
        self.assertEqual(len(self.stub_mgr.started_calls), 1)
        self.assertEqual(self.stub_mgr.started_calls[0]["only"], {"flow": "bug_triage"})

        # 2. Concurrent run must return 409 Conflict
        conflict_resp = self.client.post(
            "/api/runs",
            json={"scenario": "v2_demo.yml"},
        )
        self.assertEqual(conflict_resp.status_code, 409)

        # 3. Run detail shows 4 pending cases and active flag
        detail_resp = self.client.get(f"/api/runs/{run_id}")
        self.assertEqual(detail_resp.status_code, 200)
        detail = detail_resp.json()
        self.assertTrue(detail["is_active"])
        self.assertEqual(len(detail["cases"]), 4)
        self.assertTrue(all(c["status"] == "pending" for c in detail["cases"]))

        # 4. Deleting active run must return 409
        self.assertEqual(self.client.delete(f"/api/runs/{run_id}").status_code, 409)

        # 5. Cancel active run
        cancel_resp = self.client.post(f"/api/runs/{run_id}/cancel")
        self.assertEqual(cancel_resp.status_code, 200)
        self.assertEqual(cancel_resp.json()["status"], "cancelled")
        self.assertEqual(self.stub_mgr.cancelled_calls, [run_id])

        # 6. Zero matched cases returns 400
        bad_filter = self.client.post(
            "/api/runs",
            json={"scenario": "v2_demo.yml", "only": {"flow": "missing_value"}},
        )
        self.assertEqual(bad_filter.status_code, 400)

        # 7. Run single case by case_ids
        single_resp = self.client.post(
            "/api/runs",
            json={"scenario": "v2_demo.yml", "case_ids": ["1"]},
        )
        self.assertEqual(single_resp.status_code, 202)
        self.assertEqual(single_resp.json()["total_cases"], 1)

    def test_import_list_and_delete_run(self):
        import_resp = self.client.post(
            "/api/runs/import",
            json={
                "scenario": "v2_demo.yml",
                "url": "https://example.test",
                "trigger": "import",
                "duration_ms": 1234,
                "cases": [
                    {
                        "case_index": 1,
                        "case_id": "status=新規",
                        "params": {"status": "新規"},
                        "status": "passed",
                        "duration_ms": 500,
                    },
                    {
                        "case_index": 2,
                        "case_id": "status=進行中",
                        "params": {"status": "進行中"},
                        "status": "failed",
                        "failed_step": 3,
                        "failed_action": "assert",
                        "error_message": "Assert text failed",
                        "screenshot_path": "run_99/case_2_fail.png",
                        "duration_ms": 734,
                    },
                ],
            },
        )
        self.assertEqual(import_resp.status_code, 201)
        created = import_resp.json()
        self.assertEqual(created["status"], "failed")
        self.assertEqual(created["passed_cases"], 1)
        self.assertEqual(created["failed_cases"], 1)

        list_resp = self.client.get("/api/runs", params={"scenario": "v2_demo.yml"})
        self.assertEqual(list_resp.status_code, 200)
        self.assertEqual(len(list_resp.json()["runs"]), 1)

        detail = self.client.get(f"/api/runs/{created['id']}").json()
        self.assertEqual(detail["cases"][1]["screenshot_url"], "/artifacts/run_99/case_2_fail.png")

        del_resp = self.client.delete(f"/api/runs/{created['id']}")
        self.assertEqual(del_resp.status_code, 200)
        self.assertEqual(self.client.get(f"/api/runs/{created['id']}").status_code, 404)

    def test_main_routine_failure_continue_screenshot_db_and_report(self):
        yml = """
URL: https://example.test/app
Main:
  - loop:
      - select:
          Status: ["新規", "進行中"]
          label: status
      - checkpoint: after_select
Expectations:
  - at: after_select
    text: "ok"
"""
        plan = expander.expand(loader.load_scenario_from_text(yml))
        self.assertEqual(len(plan.cases), 2)

        # Verify filter_cases helper
        filtered = main_routine.filter_cases(plan.cases, only_filters=["status=進行中"])
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0].index, 2)
        filtered_by_idx = main_routine.filter_cases(plan.cases, case_selectors=["1"])
        self.assertEqual(len(filtered_by_idx), 1)
        self.assertEqual(filtered_by_idx[0].index, 1)

        mock_driver = MagicMock()
        mock_driver.get_screenshot_as_png.return_value = b"\x89PNG\r\n\x1a\nFAKEPNG"

        def fake_exec(op_dict, _vars=None):
            if op_dict["action"] == "assert" and _vars.get("case_index") == "2":
                raise AssertionError("Simulated failure on case 2")
            return True

        report_file = self.tmp_path / "report.json"

        with patch("main_routine.helium.start_chrome") as mock_start, \
             patch("main_routine.helium.kill_browser") as mock_kill, \
             patch("main_routine.helium.go_to") as mock_goto, \
             patch("main_routine.helium.get_driver", return_value=mock_driver), \
             patch("main_routine.Executor.exec_operation", side_effect=fake_exec), \
             patch("main_routine.Executor.update_status_badge"):
            summary = main_routine.run_plan(
                plan,
                scenario_name="inline_test.yml",
                use_db=True,
                db_url=self.db_url,
                report_path=str(report_file),
                artifacts_dir=self.artifacts_dir,
            )

        mock_start.assert_called_once_with("https://example.test/app")
        mock_kill.assert_called_once()
        mock_goto.assert_called()

        self.assertEqual(summary["status"], "failed")
        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["passed"], 1)
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["exit_code"], 1)

        # Screenshot file created on disk
        rel_shot = summary["cases"][1]["screenshot"]
        self.assertIsNotNone(rel_shot)
        shot_path = self.artifacts_dir / rel_shot
        self.assertTrue(shot_path.exists())
        self.assertTrue(shot_path.read_bytes().startswith(b"\x89PNG"))

        # JSON report created on disk
        self.assertTrue(report_file.exists())
        report_data = json.loads(report_file.read_text(encoding="utf-8"))
        self.assertEqual(report_data["passed"], 1)
        self.assertEqual(report_data["failed"], 1)

        # Verify SQLite contents via API GET /api/runs/{run_id}
        api_detail = self.client.get(f"/api/runs/{summary['run_id']}").json()
        self.assertEqual(api_detail["status"], "failed")
        self.assertEqual(api_detail["passed_cases"], 1)
        self.assertEqual(api_detail["failed_cases"], 1)
        self.assertEqual(api_detail["cases"][0]["status"], "passed")
        self.assertEqual(api_detail["cases"][1]["status"], "failed")
        self.assertIn("Simulated failure on case 2", api_detail["cases"][1]["error_message"])
        self.assertEqual(api_detail["cases"][1]["screenshot_url"], f"/artifacts/{rel_shot}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
