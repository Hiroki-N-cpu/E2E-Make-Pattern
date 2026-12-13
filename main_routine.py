import argparse
import json
import os
from pathlib import Path
import signal
import sys
import threading
import time
import traceback
from typing import Any, Dict, List, Optional

import helium

import db
import expander
import loader
from executor import Executor


def print_dry_run(plan):
    print(f"URL: {plan.url}")
    print(f"Setup steps: {len(plan.setup_steps)}")
    print(f"Total cases: {len(plan.cases)}")
    print(f"Teardown steps: {len(plan.teardown_steps)}")
    for warning in plan.warnings:
        print(f"WARNING: {warning}")
    for case in plan.cases:
        print(
            f"  [{case.index}] {case.id} "
            f"(steps={len(case.steps)}, asserts={len(case.expectations)})"
        )


def filter_cases(
    cases: List[Any],
    case_selectors: Optional[List[str]] = None,
    only_filters: Optional[List[str]] = None,
) -> List[Any]:
    """Filter TestCases by --case selectors (index or id) and --only label=value constraints."""
    selected = list(cases)

    if case_selectors:
        wanted = set()
        for raw in case_selectors:
            for item in str(raw).split(","):
                item = item.strip()
                if item:
                    wanted.add(item)
        if wanted:
            selected = [
                c for c in selected if str(c.index) in wanted or c.id in wanted
            ]

    if only_filters:
        parsed_filters: List[tuple[str, str]] = []
        for expr in only_filters:
            if "=" not in expr:
                raise ValueError(f"--only filter must be 'label=value', got: {expr!r}")
            key, val = expr.split("=", 1)
            parsed_filters.append((key.strip(), val.strip()))
        for key, val in parsed_filters:
            selected = [c for c in selected if str(c.params.get(key, "")) == val]

    return selected


def _build_filter_summary(
    case_selectors: Optional[List[str]],
    only_filters: Optional[List[str]],
) -> Optional[str]:
    parts: List[str] = []
    if case_selectors:
        parts.append(f"case={','.join(case_selectors)}")
    if only_filters:
        parts.append(f"only={','.join(only_filters)}")
    return " | ".join(parts) if parts else None


def _sync_db_run_start(
    session_factory,
    *,
    run_id: Optional[int],
    scenario_name: str,
    plan: Any,
    filter_summary: Optional[str],
    trigger: str,
) -> tuple[int, Dict[int, int]]:
    warnings_json = json.dumps(list(getattr(plan, "warnings", []) or []), ensure_ascii=False)
    case_row_ids: Dict[int, int] = {}

    with session_factory() as session:
        if run_id is not None:
            run_row = session.get(db.TestRun, run_id)
            if run_row is None:
                raise ValueError(f"TestRun {run_id} not found in database")
            run_row.url = plan.url
            run_row.total_cases = len(plan.cases)
            run_row.completed_cases = 0
            run_row.passed_cases = 0
            run_row.failed_cases = 0
            run_row.warnings_json = warnings_json
            run_row.error_message = None
            run_row.status = "running"
            if filter_summary and not run_row.filter_summary:
                run_row.filter_summary = filter_summary

            existing_cases = list(run_row.cases)
            existing_by_index = {cr.case_index: cr for cr in existing_cases}
            expected_indices = {c.index for c in plan.cases}
            if set(existing_by_index.keys()) != expected_indices:
                for old in existing_cases:
                    session.delete(old)
                session.flush()
                existing_by_index = {}

            for case in plan.cases:
                cr = existing_by_index.get(case.index)
                if cr is None:
                    cr = db.CaseResult(
                        run_id=run_row.id,
                        case_index=case.index,
                        case_id=case.id,
                        loop_label=case.loop_label,
                        params_json=json.dumps(case.params, ensure_ascii=False),
                        expectations_json=json.dumps(case.expectations, ensure_ascii=False),
                        steps_count=len(case.steps),
                        status="pending",
                    )
                    session.add(cr)
                    session.flush()
                else:
                    cr.case_id = case.id
                    cr.loop_label = case.loop_label
                    cr.params_json = json.dumps(case.params, ensure_ascii=False)
                    cr.expectations_json = json.dumps(case.expectations, ensure_ascii=False)
                    cr.steps_count = len(case.steps)
                    cr.status = "pending"
                    cr.failed_step = None
                    cr.failed_action = None
                    cr.error_message = None
                    cr.screenshot_path = None
                    cr.duration_ms = None
                    cr.started_at = None
                    cr.finished_at = None
                case_row_ids[case.index] = cr.id
            session.commit()
            return run_row.id, case_row_ids

        run_row = db.TestRun(
            scenario=scenario_name,
            url=plan.url,
            status="running",
            trigger=trigger,
            filter_summary=filter_summary,
            total_cases=len(plan.cases),
            completed_cases=0,
            passed_cases=0,
            failed_cases=0,
            warnings_json=warnings_json,
            started_at=db.utc_now(),
        )
        session.add(run_row)
        session.flush()
        for case in plan.cases:
            cr = db.CaseResult(
                run_id=run_row.id,
                case_index=case.index,
                case_id=case.id,
                loop_label=case.loop_label,
                params_json=json.dumps(case.params, ensure_ascii=False),
                expectations_json=json.dumps(case.expectations, ensure_ascii=False),
                steps_count=len(case.steps),
                status="pending",
            )
            session.add(cr)
            session.flush()
            case_row_ids[case.index] = cr.id
        session.commit()
        return run_row.id, case_row_ids


def _update_case_running(session_factory, case_row_id: int) -> None:
    with session_factory() as session:
        cr = session.get(db.CaseResult, case_row_id)
        if cr is not None:
            cr.status = "running"
            cr.started_at = db.utc_now()
            session.commit()


def _update_case_finished(
    session_factory,
    run_id: int,
    case_row_id: int,
    *,
    status: str,
    completed_cases: int,
    passed_cases: int,
    failed_cases: int,
    duration_ms: int,
    failed_step: Optional[int] = None,
    failed_action: Optional[str] = None,
    error_message: Optional[str] = None,
    screenshot_path: Optional[str] = None,
) -> None:
    with session_factory() as session:
        cr = session.get(db.CaseResult, case_row_id)
        if cr is not None:
            cr.status = status
            cr.failed_step = failed_step
            cr.failed_action = failed_action
            cr.error_message = error_message
            cr.screenshot_path = screenshot_path
            cr.duration_ms = duration_ms
            cr.finished_at = db.utc_now()
        run_row = session.get(db.TestRun, run_id)
        if run_row is not None:
            run_row.completed_cases = completed_cases
            run_row.passed_cases = passed_cases
            run_row.failed_cases = failed_cases
        session.commit()


def _finalize_db_run(
    session_factory,
    run_id: int,
    *,
    status: str,
    completed_cases: int,
    passed_cases: int,
    failed_cases: int,
    duration_ms: int,
    error_message: Optional[str] = None,
) -> None:
    with session_factory() as session:
        run_row = session.get(db.TestRun, run_id)
        if run_row is not None:
            run_row.status = status
            run_row.completed_cases = completed_cases
            run_row.passed_cases = passed_cases
            run_row.failed_cases = failed_cases
            run_row.duration_ms = duration_ms
            run_row.finished_at = db.utc_now()
            if error_message:
                run_row.error_message = error_message
            for cr in run_row.cases:
                if cr.status in ("pending", "running"):
                    cr.status = "skipped"
        session.commit()


def _capture_screenshot_best_effort(
    run_id: Optional[int],
    case_index: int,
    artifacts_dir: Optional[Path] = None,
) -> Optional[str]:
    try:
        driver = helium.get_driver()
        if driver is None:
            return None
        png_bytes = driver.get_screenshot_as_png()
        if not png_bytes:
            return None
        effective_run_id = run_id if run_id is not None else 0
        return db.save_screenshot_bytes(
            effective_run_id, case_index, png_bytes, artifacts_dir=artifacts_dir
        )
    except Exception:
        return None


def _write_json_report(report_path: str, payload: Dict[str, Any]) -> None:
    target = Path(report_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def run_plan(
    plan,
    *,
    scenario_name: str = "",
    run_id: Optional[int] = None,
    use_db: bool = True,
    db_url: Optional[str] = None,
    report_path: Optional[str] = None,
    wait_after: float = 0.0,
    filter_summary: Optional[str] = None,
    trigger: str = "cli",
    artifacts_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    total_cases = len(plan.cases)
    run_timestamp = time.strftime("%Y%m%d_%H%M%S")
    run_t0 = time.monotonic()

    session_factory = None
    case_row_ids: Dict[int, int] = {}
    if use_db:
        _, session_factory = db.init_db(db_url)
        run_id, case_row_ids = _sync_db_run_start(
            session_factory,
            run_id=run_id,
            scenario_name=scenario_name,
            plan=plan,
            filter_summary=filter_summary,
            trigger=trigger,
        )

    cancel_state = {"cancelled": False}
    prev_handlers: Dict[int, Any] = {}
    if threading.current_thread() is threading.main_thread():
        def _handle_signal(_signum, _frame):
            cancel_state["cancelled"] = True

        for sig_name in ("SIGINT", "SIGTERM"):
            sig = getattr(signal, sig_name, None)
            if sig is not None:
                try:
                    prev_handlers[sig] = signal.getsignal(sig)
                    signal.signal(sig, _handle_signal)
                except (ValueError, OSError):
                    pass

    case_reports: List[Dict[str, Any]] = []
    passed_count = 0
    failed_count = 0
    completed_count = 0
    final_status = "passed"
    run_error: Optional[str] = None
    browser_started = False

    try:
        try:
            helium.start_chrome(plan.url)
            browser_started = True
        except Exception as exc:
            traceback.print_exc()
            final_status = "error"
            run_error = f"Browser start failed: {exc}"

        if browser_started:
            # Execute Setup steps
            try:
                setup_vars = {
                    "case_id": "setup",
                    "case_index": "0",
                    "timestamp": run_timestamp,
                }
                for step in plan.setup_steps:
                    if cancel_state["cancelled"]:
                        break
                    op_dict = step.to_exec_dict()
                    print(op_dict)
                    target = Executor._unwrap(op_dict.get("objects", ""))
                    status_text = f"準備中 | {op_dict['action']} {target}".strip()
                    Executor.update_status_badge(status_text)
                    Executor.exec_operation(op_dict, setup_vars)
                    Executor.update_status_badge(status_text)
            except Exception as exc:
                traceback.print_exc()
                _capture_screenshot_best_effort(run_id, 0, artifacts_dir=artifacts_dir)
                final_status = "error"
                run_error = f"Setup failed: {exc}"

        if browser_started and run_error is None and not cancel_state["cancelled"]:
            # Execute each TestCase independently without stopping on failure
            for case in plan.cases:
                if cancel_state["cancelled"]:
                    break

                case_t0 = time.monotonic()
                case_row_id = case_row_ids.get(case.index)
                if session_factory is not None and case_row_id is not None:
                    _update_case_running(session_factory, case_row_id)

                case_vars = {
                    "case_id": case.id,
                    "case_index": str(case.index),
                    "timestamp": run_timestamp,
                }
                pattern_label = f"パターン {case.index} / {total_cases}"
                last_step_idx = 0
                last_action_desc = ""

                try:
                    for step_idx, step in enumerate(case.steps, start=1):
                        if cancel_state["cancelled"]:
                            break
                        op_dict = step.to_exec_dict()
                        print(op_dict)
                        target = Executor._unwrap(op_dict.get("objects", ""))
                        last_step_idx = step_idx
                        last_action_desc = f"{op_dict['action']} {target}".strip()
                        status_text = f"{pattern_label} | {last_action_desc}"
                        Executor.update_status_badge(status_text)
                        Executor.exec_operation(op_dict, case_vars)
                        Executor.update_status_badge(status_text)

                    if cancel_state["cancelled"]:
                        break

                    case_dur_ms = int((time.monotonic() - case_t0) * 1000)
                    passed_count += 1
                    completed_count += 1
                    if session_factory is not None and case_row_id is not None:
                        _update_case_finished(
                            session_factory,
                            run_id,
                            case_row_id,
                            status="passed",
                            completed_cases=completed_count,
                            passed_cases=passed_count,
                            failed_cases=failed_count,
                            duration_ms=case_dur_ms,
                        )
                    case_reports.append(
                        {
                            "case_index": case.index,
                            "case_id": case.id,
                            "params": case.params,
                            "status": "PASS",
                            "failed_step": None,
                            "failed_action": None,
                            "error": None,
                            "screenshot": None,
                            "duration_ms": case_dur_ms,
                        }
                    )
                except Exception as exc:
                    traceback.print_exc()
                    print(exc.args)
                    case_dur_ms = int((time.monotonic() - case_t0) * 1000)
                    screenshot_rel = _capture_screenshot_best_effort(
                        run_id, case.index, artifacts_dir=artifacts_dir
                    )
                    failed_count += 1
                    completed_count += 1
                    if session_factory is not None and case_row_id is not None:
                        _update_case_finished(
                            session_factory,
                            run_id,
                            case_row_id,
                            status="failed",
                            completed_cases=completed_count,
                            passed_cases=passed_count,
                            failed_cases=failed_count,
                            duration_ms=case_dur_ms,
                            failed_step=last_step_idx,
                            failed_action=last_action_desc,
                            error_message=str(exc),
                            screenshot_path=screenshot_rel,
                        )
                    case_reports.append(
                        {
                            "case_index": case.index,
                            "case_id": case.id,
                            "params": case.params,
                            "status": "FAIL",
                            "failed_step": last_step_idx,
                            "failed_action": last_action_desc,
                            "error": str(exc),
                            "screenshot": screenshot_rel,
                            "duration_ms": case_dur_ms,
                        }
                    )
                    # Best-effort return to base URL before the next case
                    try:
                        helium.go_to(plan.url)
                    except Exception:
                        pass

        # Best-effort Teardown
        if browser_started and not cancel_state["cancelled"]:
            try:
                teardown_vars = {
                    "case_id": "teardown",
                    "case_index": str(total_cases + 1),
                    "timestamp": run_timestamp,
                }
                for step in plan.teardown_steps:
                    if cancel_state["cancelled"]:
                        break
                    op_dict = step.to_exec_dict()
                    print(op_dict)
                    target = Executor._unwrap(op_dict.get("objects", ""))
                    status_text = f"後片付け | {op_dict['action']} {target}".strip()
                    Executor.update_status_badge(status_text)
                    Executor.exec_operation(op_dict, teardown_vars)
                    Executor.update_status_badge(status_text)
            except Exception as exc:
                traceback.print_exc()
                print(exc.args)

        if run_error is None:
            if cancel_state["cancelled"]:
                final_status = "cancelled"
            elif failed_count > 0:
                final_status = "failed"
            else:
                final_status = "passed"

        if browser_started:
            badge = (
                f"完了 ({passed_count} PASS / {failed_count} FAIL)"
                if final_status in ("passed", "failed")
                else f"終了 ({final_status})"
            )
            Executor.update_status_badge(badge)

        total_dur_ms = int((time.monotonic() - run_t0) * 1000)
        if session_factory is not None and run_id is not None:
            _finalize_db_run(
                session_factory,
                run_id,
                status=final_status,
                completed_cases=completed_count,
                passed_cases=passed_count,
                failed_cases=failed_count,
                duration_ms=total_dur_ms,
                error_message=run_error,
            )
    finally:
        if browser_started:
            if wait_after > 0:
                time.sleep(wait_after)
            try:
                helium.kill_browser()
            except Exception:
                pass
        for sig, handler in prev_handlers.items():
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError):
                pass

    summary = {
        "run_id": run_id,
        "scenario": scenario_name,
        "url": plan.url,
        "status": final_status,
        "total": total_cases,
        "passed": passed_count,
        "failed": failed_count,
        "error": run_error,
        "cases": case_reports,
        "exit_code": 0 if final_status == "passed" else 1,
    }
    if report_path:
        _write_json_report(
            report_path,
            {
                "scenario": scenario_name,
                "url": plan.url,
                "status": final_status,
                "total": total_cases,
                "passed": passed_count,
                "failed": failed_count,
                "error": run_error,
                "cases": case_reports,
            },
        )
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description="YAML-driven browser operation runner")
    parser.add_argument("filename", help="Path to YAML scenario file")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and expand scenario without launching a browser",
    )
    parser.add_argument(
        "--max-cases",
        type=int,
        default=1000,
        help="Maximum allowed expanded test cases (default: 1000)",
    )
    parser.add_argument(
        "--case",
        action="append",
        dest="cases",
        help="Run only matching case index or case_id (repeatable)",
    )
    parser.add_argument(
        "--only",
        action="append",
        dest="only",
        help="Filter cases by label=value parameter match (repeatable)",
    )
    parser.add_argument(
        "--report",
        default=None,
        help="Output JSON report file path",
    )
    parser.add_argument(
        "--run-id",
        type=int,
        default=None,
        help="Attach to an existing TestRun row ID in SQLite",
    )
    parser.add_argument(
        "--no-db",
        action="store_true",
        help="Disable SQLite execution history recording",
    )
    parser.add_argument(
        "--db-url",
        default=None,
        help="Override database URL (default: DATABASE_URL env or local runs.db)",
    )
    parser.add_argument(
        "--wait-after",
        type=float,
        default=0.0,
        help="Seconds to keep browser open after completion (default: 0)",
    )
    args = parser.parse_args(argv)

    scenario = loader.load_scenario(args.filename)
    plan = expander.expand(scenario, max_cases=args.max_cases)
    plan.cases = filter_cases(plan.cases, case_selectors=args.cases, only_filters=args.only)

    if args.dry_run:
        print_dry_run(plan)
        return 0

    scenario_name = os.path.basename(args.filename)
    summary = run_plan(
        plan,
        scenario_name=scenario_name,
        run_id=args.run_id,
        use_db=not args.no_db,
        db_url=args.db_url,
        report_path=args.report,
        wait_after=args.wait_after,
        filter_summary=_build_filter_summary(args.cases, args.only),
        trigger="web" if args.run_id is not None else "cli",
    )
    print(
        f"Run finished: status={summary['status']} "
        f"passed={summary['passed']}/{summary['total']} failed={summary['failed']}"
    )
    return summary["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
