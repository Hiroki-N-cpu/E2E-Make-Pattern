import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import convert
import expander
import loader
import main_routine
import yml_dot_converter
import yml_md_converter
import yml_mermaid_converter
import yml_tsv_converter
from executor import Executor


class TestV2Pipeline(unittest.TestCase):
    def test_existing_yaml_backward_compatibility(self):
        existing_files = [
            ("sample.yml", 3),
            ("demo_features.yml", 16),
            ("redmine_full_demo.yml", 8),
            ("redmine_ops_scenario.yml", 8),
            ("frameworkmst_test.yml", 24),
            ("operation.yml", 18),
        ]
        for fname, expected_count in existing_files:
            if not os.path.exists(fname):
                continue
            with self.subTest(file=fname):
                scenario = loader.load_scenario(fname)
                plan = expander.expand(scenario)
                self.assertEqual(len(plan.cases), expected_count)

    def test_v2_demo_verb_keys_label_when_and_expectations(self):
        scenario = loader.load_scenario("v2_demo.yml")
        plan = expander.expand(scenario)
        # ticket_flow (2) x status (2) x optional_follow_up (2) = 8 cases
        self.assertEqual(len(plan.cases), 8)
        self.assertEqual(plan.warnings, [])

        # Check deterministic case IDs and conditional expectations
        by_id = {c.id: c for c in plan.cases}
        c_bug_prog_skip = by_id["flow=bug_triage,followup=(スキップ),status=進行中"]
        self.assertEqual(len(c_bug_prog_skip.expectations), 2)
        self.assertEqual(c_bug_prog_skip.expectations[1]["fields"]["Priority"], "急いで")

        c_bug_new_follow = by_id["flow=bug_triage,followup=follow_up,status=新規"]
        # Common expect + followup expect (status=新規 does not match status=進行中)
        self.assertEqual(len(c_bug_new_follow.expectations), 2)
        self.assertEqual(c_bug_new_follow.expectations[1]["text"], "Successful update.")

        c_feat_prog_follow = by_id["flow=feature_triage,followup=follow_up,status=進行中"]
        # Common expect + feature_triage(OR list) expect + followup expect = 3
        self.assertEqual(len(c_feat_prog_follow.expectations), 3)
        # Verify checkpoint markers are replaced by assert steps in-place
        step_actions = [s.action for s in c_feat_prog_follow.steps]
        self.assertNotIn("checkpoint", step_actions)
        self.assertEqual(step_actions.count("assert"), 3)

    def test_expectations_omitted_at_and_inline_compat(self):
        yml = """
Functions:
  - name: f1
    main:
      - click: A
  - name: f2
    main:
      - click: B
Patterns:
  - name: p
    pattern: "(f1|f2)"
Main:
  - loop:
      - call: { pattern: p, label: branch }
      - expect:
          text: inline_ok
Expectations:
  - when: { branch: f1 }
    text: end_of_loop_ok
"""
        plan = expander.expand(loader.load_scenario_from_text(yml))
        self.assertEqual(len(plan.cases), 2)
        self.assertEqual(plan.warnings, [])
        self.assertEqual(len(plan.cases[0].expectations), 2)
        self.assertEqual(plan.cases[0].expectations[0]["text"], "inline_ok")
        self.assertEqual(plan.cases[0].expectations[1]["text"], "end_of_loop_ok")
        self.assertEqual(len(plan.cases[1].expectations), 1)
        self.assertEqual(plan.cases[1].expectations[0]["text"], "inline_ok")

    def test_expectations_validation_errors_and_zero_warning(self):
        # 1. Unknown checkpoint name in Expectations
        with self.assertRaises(ValueError):
            loader.load_scenario_from_text(
                """
Main:
  - loop:
      - click: A
      - checkpoint: real_cp
Expectations:
  - at: missing_cp
    text: ok
"""
            )

        # 2. Invalid when key in Expectations
        with self.assertRaises(ValueError):
            expander.expand(
                loader.load_scenario_from_text(
                    """
Main:
  - loop:
      - select: { Status: ["新規", "進行中"], label: status }
      - checkpoint: after
Expectations:
  - at: after
    when: { wrong_key: "新規" }
    text: ok
"""
                )
            )

        # 3. Invalid when value in Expectations
        with self.assertRaises(ValueError):
            expander.expand(
                loader.load_scenario_from_text(
                    """
Main:
  - loop:
      - select: { Status: ["新規", "進行中"], label: status }
      - checkpoint: after
Expectations:
  - at: after
    when: { status: "存在しない" }
    text: ok
"""
                )
            )

        # 4. Zero expectation warning via Expectations
        plan = expander.expand(
            loader.load_scenario_from_text(
                """
Main:
  - loop:
      - select: { Status: ["新規", "進行中"], label: status }
      - checkpoint: after
Expectations:
  - at: after
    when: { status: "新規" }
    text: ok
"""
            )
        )
        self.assertEqual(len(plan.warnings), 1)
        self.assertIn("status=進行中", plan.warnings[0])

    def test_zero_expectation_warning(self):
        yml = """
Functions:
  - name: f1
    main:
      - click: A
  - name: f2
    main:
      - click: B
Patterns:
  - name: p
    pattern: "(f1|f2)"
Main:
  - loop:
      - call: { pattern: p, label: branch }
      - expect:
          when: { branch: f1 }
          text: ok
"""
        plan = expander.expand(loader.load_scenario_from_text(yml))
        self.assertEqual(len(plan.cases), 2)
        self.assertEqual(len(plan.warnings), 1)
        self.assertIn("branch=f2", plan.warnings[0])

    def test_static_validation_errors(self):
        # 1. Cyclic function
        with self.assertRaises(ValueError):
            loader.load_scenario_from_text(
                """
Functions:
  - name: a
    main: [{ call: b }]
  - name: b
    main: [{ call: a }]
Main:
  - call: a
"""
            )

        # 2. Duplicate LABEL in same loop
        with self.assertRaises(ValueError):
            loader.load_scenario_from_text(
                """
Main:
  - loop:
      - select: { Status: ["A", "B"], label: dup }
      - select: { Priority: ["X", "Y"], label: dup }
"""
            )

        # 3. Unknown LABEL in when
        with self.assertRaises(ValueError):
            expander.expand(
                loader.load_scenario_from_text(
                    """
Main:
  - loop:
      - select: { Status: ["A", "B"], label: status }
      - expect:
          when: { unknown_lbl: "A" }
          text: ok
"""
                )
            )

        # 4. Unknown value in when
        with self.assertRaises(ValueError):
            expander.expand(
                loader.load_scenario_from_text(
                    """
Main:
  - loop:
      - select: { Status: ["A", "B"], label: status }
      - expect:
          when: { status: "NONEXISTENT" }
          text: ok
"""
                )
            )

        # 5. Exceeds max_cases
        with self.assertRaises(ValueError):
            expander.expand(
                loader.load_scenario_from_text(
                    """
Main:
  - loop:
      - select: { A: ["1", "2", "3"] }
      - select: { B: ["4", "5", "6"] }
"""
                ),
                max_cases=5,
            )

    def test_variable_resolution_and_save_mock(self):
        vars_dict = {"case_id": "flow=a", "case_index": "1", "timestamp": "20261207"}
        resolved = expander.resolve_variables(
            {"url": "/issues/${issue_id}", "text": "ID=${case_index}-${timestamp}"},
            vars_dict,
        )
        # Unknown ${issue_id} stays intact until save runs
        self.assertEqual(resolved["url"], "/issues/${issue_id}")
        self.assertEqual(resolved["text"], "ID=1-20261207")

        mock_driver = MagicMock()
        mock_driver.current_url = "https://my.redmine.jp/demo/issues/98765"
        with patch("executor.get_driver", return_value=mock_driver):
            Executor.exec_operation(
                {
                    "action": "save",
                    "objects": "",
                    "values": "",
                    "second": 0,
                    "save_spec": {"var": "issue_id", "from": "url", "regex": r"/issues/(\d+)"},
                },
                vars_dict,
            )
        self.assertEqual(vars_dict["issue_id"], "98765")
        resolved_after = expander.resolve_variables("/issues/${issue_id}", vars_dict)
        self.assertEqual(resolved_after, "/issues/98765")

    def test_converters_include_expected_results_column(self):
        with open("v2_demo.yml", encoding="utf-8") as f:
            yml_text = f.read()
        md = yml_md_converter.convert_to_markdown(yml_text, title="v2テスト")
        tsv = yml_tsv_converter.convert_to_tsv(yml_text)
        self.assertIn("期待結果", md)
        self.assertIn("Successful update.", md)
        self.assertIn("期待結果", tsv)
        self.assertIn("Successful update.", tsv)

    def test_dry_run_cli(self):
        rc = main_routine.main(["v2_demo.yml", "--dry-run"])
        self.assertEqual(rc, 0)

    def test_mermaid_dot_and_unified_convert_cli(self):
        with open("v2_demo.yml", encoding="utf-8") as f:
            yml_text = f.read()
        mmd = yml_mermaid_converter.convert_to_mermaid(yml_text)
        dot = yml_dot_converter.convert_to_dot(yml_text)
        self.assertIn("flowchart TD", mmd)
        self.assertIn("ticket_flow", mmd)
        self.assertIn("digraph BrowserOperation", dot)
        self.assertIn("ticket_flow", dot)

        with tempfile.TemporaryDirectory() as tmpdir:
            # 1. Explicit -f md / tsv / mermaid / dot
            for fmt, ext in [("md", ".md"), ("tsv", ".tsv"), ("mermaid", ".mmd"), ("dot", ".dot")]:
                out_file = os.path.join(tmpdir, f"explicit{ext}")
                rc = convert.main(["v2_demo.yml", "-f", fmt, "-o", out_file])
                self.assertEqual(rc, 0)
                self.assertTrue(os.path.exists(out_file))

            # 2. Auto-detect from -o extension
            auto_file = os.path.join(tmpdir, "auto.mmd")
            rc = convert.main(["v2_demo.yml", "-o", auto_file])
            self.assertEqual(rc, 0)
            self.assertTrue(os.path.exists(auto_file))

            # 3. -f all to output directory
            all_dir = os.path.join(tmpdir, "all_out")
            rc = convert.main(["v2_demo.yml", "-f", "all", "-o", all_dir])
            self.assertEqual(rc, 0)
            for ext in (".md", ".tsv", ".mmd", ".dot"):
                self.assertTrue(os.path.exists(os.path.join(all_dir, f"v2_demo{ext}")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
