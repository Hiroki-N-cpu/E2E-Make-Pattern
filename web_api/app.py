"""FastAPI application for browser_operation scenarios, runs, and React UI serving."""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import selectinload

import db
import expander
import loader
import main_routine
from model import ExpandedPlan, LoopBlock, Scenario, Step
import regex_parser
from web_api.runner_manager import RunConflictError, RunnerManager
from web_api.schemas import (
    CaseResultView,
    CaseView,
    ExpectationRuleView,
    FactorView,
    FunctionView,
    MainItemView,
    PatternBindingView,
    PatternExpansionView,
    PatternView,
    RunCreateRequest,
    RunDetail,
    RunImportRequest,
    RunListResponse,
    RunSummary,
    ScenarioDetail,
    ScenarioSummary,
    StepView,
)
import yml_md_converter
import yml_mermaid_converter


def _list_scenario_files(workspace_dir: Path) -> List[Path]:
    files = [
        p
        for p in workspace_dir.iterdir()
        if p.is_file() and p.suffix.lower() == ".yml" and not p.name.startswith(".")
    ]
    return sorted(files, key=lambda p: p.name.lower())


def _resolve_scenario_path(workspace_dir: Path, name: str) -> Path:
    if not name or "/" in name or "\\" in name or ".." in name:
        raise HTTPException(status_code=404, detail=f"Scenario not found: {name}")
    allowed = {p.name: p for p in _list_scenario_files(workspace_dir)}
    path = allowed.get(name)
    if path is None:
        raise HTTPException(status_code=404, detail=f"Scenario not found: {name}")
    return path


def _step_to_view(index: int, st: Step) -> StepView:
    if st.action == "assert":
        summary = f"検証: {yml_md_converter._format_assert_summary(st.assert_spec or {})}"
    elif st.action == "call":
        if st.func:
            summary = f"関数「{st.func}」を呼び出し"
        else:
            summary = f"パターン「{st.pattern}」を呼び出し"
    else:
        override_target = (
            " / ".join(str(x) for x in st.target)
            if isinstance(st.target, list) and len(st.target) > 1
            else None
        )
        override_val = (
            " / ".join(str(x) for x in st.value)
            if isinstance(st.value, list) and len(st.value) > 1
            else None
        )
        summary = yml_md_converter._format_step_plain(
            st, override_target=override_target, override_val=override_val
        )
    return StepView(
        index=index,
        action=st.action,
        summary=summary,
        target=st.target,
        value=st.value,
        second=st.second,
        func=st.func,
        pattern=st.pattern,
        label=st.label,
        when=dict(st.when) if st.when else None,
        assert_spec=dict(st.assert_spec or {}),
        save_spec=dict(st.save_spec or {}),
    )


def _build_main_items_view(scenario: Scenario) -> List[MainItemView]:
    items_view: List[MainItemView] = []
    for idx, item in enumerate(scenario.main_items, start=1):
        if isinstance(item, LoopBlock):
            items_view.append(
                MainItemView(
                    index=idx,
                    kind="loop",
                    label=item.label,
                    steps=[
                        _step_to_view(s_idx, st)
                        for s_idx, st in enumerate(item.steps, start=1)
                    ],
                )
            )
        else:
            items_view.append(
                MainItemView(
                    index=idx,
                    kind="step",
                    label=item.label,
                    step=_step_to_view(idx, item),
                )
            )
    return items_view


def _run_to_summary(row: db.TestRun) -> RunSummary:
    return RunSummary(
        id=row.id,
        scenario=row.scenario,
        url=row.url,
        status=row.status,
        trigger=row.trigger,
        filter_summary=row.filter_summary,
        total_cases=row.total_cases,
        completed_cases=row.completed_cases,
        passed_cases=row.passed_cases,
        failed_cases=row.failed_cases,
        started_at=row.started_at,
        finished_at=row.finished_at,
        duration_ms=row.duration_ms,
        error_message=row.error_message,
    )


def _case_result_to_view(cr: db.CaseResult) -> CaseResultView:
    params = json.loads(cr.params_json or "{}")
    expectations = json.loads(cr.expectations_json or "[]")
    exp_summaries = [
        yml_md_converter._format_assert_summary(spec) for spec in expectations
    ]
    screenshot_url = f"/artifacts/{cr.screenshot_path}" if cr.screenshot_path else None
    return CaseResultView(
        id=cr.id,
        case_index=cr.case_index,
        case_id=cr.case_id,
        loop_label=cr.loop_label,
        params=params,
        expectations=expectations,
        expectation_summaries=exp_summaries,
        steps_count=cr.steps_count,
        status=cr.status,
        failed_step=cr.failed_step,
        failed_action=cr.failed_action,
        error_message=cr.error_message,
        screenshot_url=screenshot_url,
        duration_ms=cr.duration_ms,
        started_at=cr.started_at,
        finished_at=cr.finished_at,
    )


def _extract_factors(plan_factor_metadata: List[Dict[str, Any]]) -> List[FactorView]:
    """Flatten expander loop metadata into deduplicated [{label, values}] entries."""
    merged: Dict[str, List[str]] = {}
    for meta in plan_factor_metadata:
        for fname, choices in meta.get("factors", []):
            label = str(fname)
            bucket = merged.setdefault(label, [])
            for choice in choices:
                val = str(choice)
                if val not in bucket:
                    bucket.append(val)
    return [FactorView(label=k, values=v) for k, v in merged.items()]


def _build_patterns_view(scenario: Scenario, plan: ExpandedPlan) -> List[PatternView]:
    patterns_view: List[PatternView] = []
    for pat_name, expr in scenario.patterns.items():
        seqs, _ = regex_parser.parse_pattern(expr)
        referenced = list(dict.fromkeys(fn for seq in seqs for fn in seq))
        expansions: List[PatternExpansionView] = []
        for exp_idx, seq in enumerate(seqs, start=1):
            display = " -> ".join(seq) if seq else "(スキップ)"
            summary = yml_md_converter._describe_pattern_seq(seq, scenario)
            case_indices = [
                case.index
                for case in plan.cases
                if any(
                    b.get("pattern") == pat_name and b.get("expansion_index") == exp_idx
                    for b in case.pattern_bindings
                )
            ]
            expansions.append(
                PatternExpansionView(
                    index=exp_idx,
                    functions=list(seq),
                    display=display,
                    summary=summary,
                    case_indices=case_indices,
                )
            )
        patterns_view.append(
            PatternView(
                name=pat_name,
                expression=expr,
                referenced_functions=referenced,
                expansion_count=len(expansions),
                expansions=expansions,
            )
        )
    return patterns_view


def _steps_call_func(steps: List[Step], target_func: str) -> bool:
    return any(st.action == "call" and st.func == target_func for st in steps)


def _build_functions_view(
    scenario: Scenario,
    plan: ExpandedPlan,
    patterns_view: List[PatternView],
) -> List[FunctionView]:
    loop_indices = [i for i, item in enumerate(scenario.main_items) if isinstance(item, LoopBlock)]
    setup_source: List[Step] = list(scenario.setup_steps)
    main_source: List[Step] = []
    teardown_source: List[Step] = list(scenario.teardown_steps)

    if not loop_indices:
        main_source.extend(st for st in scenario.main_items if isinstance(st, Step))
    else:
        first_loop = loop_indices[0]
        last_loop = loop_indices[-1]
        setup_source.extend(st for st in scenario.main_items[:first_loop] if isinstance(st, Step))
        for item in scenario.main_items[first_loop : last_loop + 1]:
            if isinstance(item, LoopBlock):
                main_source.extend(item.steps)
            elif isinstance(item, Step):
                main_source.append(item)
        teardown_source = [
            st for st in scenario.main_items[last_loop + 1 :] if isinstance(st, Step)
        ] + teardown_source

    functions_view: List[FunctionView] = []
    for fn_name, fn_steps in scenario.functions.items():
        calls_functions = list(
            dict.fromkeys(st.func for st in fn_steps if st.action == "call" and st.func)
        )
        used_in_patterns = [
            pv.name for pv in patterns_view if fn_name in pv.referenced_functions
        ]
        used_in_sections: List[str] = []
        if _steps_call_func(setup_source, fn_name):
            used_in_sections.append("Setup")
        if _steps_call_func(main_source, fn_name):
            used_in_sections.append("Main")
        if _steps_call_func(teardown_source, fn_name):
            used_in_sections.append("Teardown")
        for other_name, other_steps in scenario.functions.items():
            if other_name != fn_name and _steps_call_func(other_steps, fn_name):
                used_in_sections.append(f"Function:{other_name}")

        case_indices = [
            case.index for case in plan.cases if fn_name in case.called_functions
        ]
        functions_view.append(
            FunctionView(
                name=fn_name,
                steps_count=len(fn_steps),
                steps=[_step_to_view(idx, st) for idx, st in enumerate(fn_steps, start=1)],
                calls_functions=calls_functions,
                used_in_patterns=used_in_patterns,
                used_in_sections=used_in_sections,
                case_indices=case_indices,
            )
        )
    return functions_view


def _read_log_tail(log_path: Path, max_bytes: int = 32768) -> str:
    if not log_path.exists():
        return ""
    data = log_path.read_bytes()
    if len(data) > max_bytes:
        return "...(truncated)...\n" + data[-max_bytes:].decode("utf-8", errors="replace")
    return data.decode("utf-8", errors="replace")


def create_app(
    workspace_dir: Optional[Path] = None,
    database_url: Optional[str] = None,
    artifacts_dir: Optional[Path] = None,
    runner_manager: Optional[RunnerManager] = None,
) -> FastAPI:
    ws_dir = Path(workspace_dir) if workspace_dir is not None else db.WORKSPACE_ROOT
    art_dir = Path(artifacts_dir) if artifacts_dir is not None else (ws_dir / "artifacts")
    art_dir.mkdir(parents=True, exist_ok=True)
    db_url = db.resolve_db_url(database_url)
    _, session_factory = db.init_db(db_url)
    mgr = runner_manager or RunnerManager(workspace_root=ws_dir, artifacts_dir=art_dir)

    app = FastAPI(title="Browser Operation Dashboard API", version="2.0.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> Dict[str, object]:
        db_kind = "sqlite" if db_url.startswith("sqlite") else db_url.split(":", 1)[0]
        return {
            "status": "ok",
            "active_run_id": mgr.active_run_id,
            "database": db_kind,
        }

    @app.get("/api/scenarios", response_model=List[ScenarioSummary])
    def list_scenarios() -> List[ScenarioSummary]:
        files = _list_scenario_files(ws_dir)
        last_runs_by_name: Dict[str, RunSummary] = {}
        with session_factory() as session:
            rows = session.scalars(
                select(db.TestRun).order_by(db.TestRun.id.desc())
            ).all()
            for row in rows:
                if row.scenario not in last_runs_by_name:
                    last_runs_by_name[row.scenario] = _run_to_summary(row)

        summaries: List[ScenarioSummary] = []
        for path in files:
            try:
                scenario = loader.load_scenario(str(path))
                plan = expander.expand(scenario)
                summaries.append(
                    ScenarioSummary(
                        name=path.name,
                        url=plan.url,
                        case_count=len(plan.cases),
                        setup_count=len(plan.setup_steps),
                        teardown_count=len(plan.teardown_steps),
                        warnings_count=len(plan.warnings),
                        has_expectations=bool(scenario.expectations)
                        or any(bool(c.expectations) for c in plan.cases),
                        last_run=last_runs_by_name.get(path.name),
                    )
                )
            except Exception as exc:
                summaries.append(
                    ScenarioSummary(
                        name=path.name,
                        parse_error=str(exc),
                        last_run=last_runs_by_name.get(path.name),
                    )
                )
        return summaries

    @app.get("/api/scenarios/{name}", response_model=ScenarioDetail)
    def get_scenario_detail(name: str) -> ScenarioDetail:
        path = _resolve_scenario_path(ws_dir, name)
        try:
            yml_text = path.read_text(encoding="utf-8")
            scenario = loader.load_scenario_from_text(yml_text)
            plan = expander.expand(scenario)
            mermaid_flow = yml_mermaid_converter.convert_to_mermaid(yml_text)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Failed to parse scenario: {exc}")

        patterns_view = _build_patterns_view(scenario, plan)
        functions_view = _build_functions_view(scenario, plan, patterns_view)

        return ScenarioDetail(
            name=path.name,
            url=plan.url,
            warnings=list(plan.warnings),
            factor_metadata=_extract_factors(plan.factor_metadata),
            setup_steps=[
                _step_to_view(idx, st) for idx, st in enumerate(plan.setup_steps, start=1)
            ],
            teardown_steps=[
                _step_to_view(idx, st) for idx, st in enumerate(plan.teardown_steps, start=1)
            ],
            raw_setup_steps=[
                _step_to_view(idx, st) for idx, st in enumerate(scenario.setup_steps, start=1)
            ],
            raw_teardown_steps=[
                _step_to_view(idx, st) for idx, st in enumerate(scenario.teardown_steps, start=1)
            ],
            main_items=_build_main_items_view(scenario),
            expectations_rules=[
                ExpectationRuleView(
                    at=rule.at,
                    when=rule.when,
                    assert_spec=dict(rule.assert_spec or {}),
                    summary=yml_md_converter._format_assert_summary(rule.assert_spec or {}),
                )
                for rule in scenario.expectations
            ],
            functions=functions_view,
            patterns=patterns_view,
            cases=[
                CaseView(
                    index=case.index,
                    id=case.id,
                    loop_label=case.loop_label,
                    params=dict(case.params),
                    steps_count=len(case.steps),
                    expectations=list(case.expectations),
                    expectation_summaries=[
                        yml_md_converter._format_assert_summary(spec)
                        for spec in case.expectations
                    ],
                    pattern_bindings=[
                        PatternBindingView(**binding)
                        for binding in case.pattern_bindings
                    ],
                    called_functions=list(case.called_functions),
                    steps=[
                        _step_to_view(idx, st) for idx, st in enumerate(case.steps, start=1)
                    ],
                )
                for case in plan.cases
            ],
            mermaid_flow=mermaid_flow,
            raw_yaml=yml_text,
        )

    @app.get("/api/runs", response_model=RunListResponse)
    def list_runs(
        scenario: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=500),
    ) -> RunListResponse:
        with session_factory() as session:
            stmt = select(db.TestRun).order_by(db.TestRun.id.desc())
            if scenario:
                stmt = stmt.where(db.TestRun.scenario == scenario)
            rows = session.scalars(stmt.limit(limit)).all()
            return RunListResponse(
                active_run_id=mgr.active_run_id,
                runs=[_run_to_summary(row) for row in rows],
            )

    @app.get("/api/runs/{run_id}", response_model=RunDetail)
    def get_run_detail(run_id: int) -> RunDetail:
        with session_factory() as session:
            row = session.scalar(
                select(db.TestRun)
                .options(selectinload(db.TestRun.cases))
                .where(db.TestRun.id == run_id)
            )
            if row is None:
                raise HTTPException(status_code=404, detail=f"Run #{run_id} not found")

            log_path = db.get_run_log_path(run_id, artifacts_dir=art_dir)
            warnings = json.loads(row.warnings_json or "[]")
            return RunDetail(
                **_run_to_summary(row).model_dump(),
                warnings=warnings,
                cases=[_case_result_to_view(cr) for cr in row.cases],
                log_text=_read_log_tail(log_path),
                is_active=(mgr.active_run_id == row.id),
            )

    @app.post("/api/runs", response_model=RunSummary, status_code=202)
    def create_run(req: RunCreateRequest) -> RunSummary:
        scenario_path = _resolve_scenario_path(ws_dir, req.scenario)
        try:
            scenario = loader.load_scenario(str(scenario_path))
            plan = expander.expand(scenario)
            only_list = [f"{k}={v}" for k, v in req.only.items()] if req.only else None
            filtered_cases = main_routine.filter_cases(
                plan.cases,
                case_selectors=req.case_ids or None,
                only_filters=only_list,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Scenario expansion failed: {exc}")

        if not filtered_cases:
            raise HTTPException(
                status_code=400,
                detail="条件に一致するテストケースがありません",
            )

        active_id = mgr.active_run_id
        if active_id is not None:
            raise HTTPException(
                status_code=409,
                detail=f"別テスト (Run #{active_id}) が実行中です",
            )

        filter_summary = main_routine._build_filter_summary(
            req.case_ids or None,
            only_list,
        )

        with session_factory() as session:
            run_row = db.TestRun(
                scenario=scenario_path.name,
                url=plan.url,
                status="running",
                trigger="web",
                filter_summary=filter_summary,
                total_cases=len(filtered_cases),
                completed_cases=0,
                passed_cases=0,
                failed_cases=0,
                warnings_json=json.dumps(list(plan.warnings), ensure_ascii=False),
                started_at=db.utc_now(),
            )
            session.add(run_row)
            session.flush()
            for case in filtered_cases:
                session.add(
                    db.CaseResult(
                        run_id=run_row.id,
                        case_index=case.index,
                        case_id=case.id,
                        loop_label=case.loop_label,
                        params_json=json.dumps(case.params, ensure_ascii=False),
                        expectations_json=json.dumps(case.expectations, ensure_ascii=False),
                        steps_count=len(case.steps),
                        status="pending",
                    )
                )
            session.commit()
            session.refresh(run_row)
            run_summary = _run_to_summary(run_row)

        try:
            mgr.start_run(
                run_summary.id,
                scenario_path,
                case_ids=req.case_ids,
                only=req.only,
                db_url=db_url,
            )
        except RunConflictError as exc:
            with session_factory() as session:
                bad = session.get(db.TestRun, run_summary.id)
                if bad is not None:
                    session.delete(bad)
                    session.commit()
            raise HTTPException(
                status_code=409,
                detail=f"別テスト (Run #{exc.active_run_id}) が実行中です",
            )
        except Exception as exc:
            with session_factory() as session:
                bad = session.get(db.TestRun, run_summary.id)
                if bad is not None:
                    bad.status = "error"
                    bad.error_message = str(exc)
                    bad.finished_at = db.utc_now()
                    session.commit()
            raise HTTPException(status_code=500, detail=f"Failed to launch runner: {exc}")

        return run_summary

    @app.post("/api/runs/{run_id}/cancel", response_model=RunSummary)
    def cancel_run(run_id: int) -> RunSummary:
        with session_factory() as session:
            row = session.get(db.TestRun, run_id)
            if row is None:
                raise HTTPException(status_code=404, detail=f"Run #{run_id} not found")
            if row.status not in ("running", "pending"):
                raise HTTPException(
                    status_code=409,
                    detail=f"Run #{run_id} is not active (status={row.status})",
                )

        cancelled = mgr.cancel_run(run_id, db_url=db_url)
        with session_factory() as session:
            row = session.get(db.TestRun, run_id)
            if not cancelled and row is not None and row.status in ("running", "pending"):
                row.status = "cancelled"
                row.finished_at = db.utc_now()
                for cr in row.cases:
                    if cr.status in ("pending", "running"):
                        cr.status = "skipped"
                session.commit()
                session.refresh(row)
            return _run_to_summary(row)

    @app.post("/api/runs/import", response_model=RunSummary, status_code=201)
    def import_run(req: RunImportRequest) -> RunSummary:
        passed_cases = sum(1 for c in req.cases if c.status == "passed")
        failed_cases = sum(1 for c in req.cases if c.status == "failed")
        completed_cases = sum(1 for c in req.cases if c.status in ("passed", "failed"))
        derived_status = req.status or ("failed" if failed_cases > 0 else "passed")
        now = db.utc_now()

        with session_factory() as session:
            run_row = db.TestRun(
                scenario=req.scenario,
                url=req.url,
                status=derived_status,
                trigger=req.trigger or "import",
                filter_summary=req.filter_summary,
                total_cases=len(req.cases),
                completed_cases=completed_cases,
                passed_cases=passed_cases,
                failed_cases=failed_cases,
                warnings_json=json.dumps(req.warnings, ensure_ascii=False),
                error_message=req.error_message,
                started_at=now,
                finished_at=now,
                duration_ms=req.duration_ms,
            )
            session.add(run_row)
            session.flush()
            for case in req.cases:
                session.add(
                    db.CaseResult(
                        run_id=run_row.id,
                        case_index=case.case_index,
                        case_id=case.case_id,
                        loop_label=case.loop_label,
                        params_json=json.dumps(case.params, ensure_ascii=False),
                        expectations_json=json.dumps(case.expectations, ensure_ascii=False),
                        steps_count=case.steps_count,
                        status=case.status,
                        failed_step=case.failed_step,
                        failed_action=case.failed_action,
                        error_message=case.error_message,
                        screenshot_path=case.screenshot_path,
                        duration_ms=case.duration_ms,
                        started_at=now,
                        finished_at=now,
                    )
                )
            session.commit()
            session.refresh(run_row)
            return _run_to_summary(run_row)

    @app.delete("/api/runs/{run_id}")
    def delete_run(run_id: int) -> Dict[str, object]:
        if mgr.active_run_id == run_id:
            raise HTTPException(
                status_code=409,
                detail=f"実行中の Run #{run_id} は削除できません",
            )
        with session_factory() as session:
            row = session.get(db.TestRun, run_id)
            if row is None:
                raise HTTPException(status_code=404, detail=f"Run #{run_id} not found")
            if row.status in ("running", "pending") and mgr.active_run_id == run_id:
                raise HTTPException(status_code=409, detail="実行中は削除できません")
            session.delete(row)
            session.commit()
        return {"deleted": run_id}

    app.mount("/artifacts", StaticFiles(directory=str(art_dir)), name="artifacts")

    dist_dir = ws_dir / "web_ui" / "dist"
    index_html = dist_dir / "index.html"
    if index_html.exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="ui-assets")

        @app.get("/", include_in_schema=False)
        def serve_spa_root():
            return FileResponse(str(index_html))

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa_fallback(full_path: str):
            if full_path.startswith(("api/", "artifacts/")) or full_path in ("api", "artifacts"):
                raise HTTPException(status_code=404, detail="Not found")
            candidate = dist_dir / full_path
            if candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(index_html))

    return app


app = create_app()
