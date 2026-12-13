"""Pydantic response and request schemas for the Web UI API."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class StepView(BaseModel):
    index: int
    action: str
    summary: str
    target: Any = ""
    value: Any = ""
    second: int = 0
    func: str = ""
    pattern: str = ""
    label: str = ""
    when: Optional[Dict[str, Any]] = None
    assert_spec: Dict[str, Any] = Field(default_factory=dict)
    save_spec: Dict[str, Any] = Field(default_factory=dict)


class MainItemView(BaseModel):
    index: int
    kind: str  # "step" | "loop"
    label: str = ""
    step: Optional[StepView] = None
    steps: List[StepView] = Field(default_factory=list)


class ExpectationRuleView(BaseModel):
    at: str = ""
    when: Optional[Dict[str, Any]] = None
    assert_spec: Dict[str, Any] = Field(default_factory=dict)
    summary: str = ""


class PatternBindingView(BaseModel):
    pattern: str
    label: str
    expansion_index: int
    functions: List[str] = Field(default_factory=list)
    display: str = ""


class CaseView(BaseModel):
    index: int
    id: str
    loop_label: str = ""
    params: Dict[str, str] = Field(default_factory=dict)
    steps_count: int
    expectations: List[Dict[str, Any]] = Field(default_factory=list)
    expectation_summaries: List[str] = Field(default_factory=list)
    pattern_bindings: List[PatternBindingView] = Field(default_factory=list)
    called_functions: List[str] = Field(default_factory=list)
    steps: List[StepView] = Field(default_factory=list)


class RunSummary(BaseModel):
    id: int
    scenario: str
    url: str = ""
    status: str
    trigger: str
    filter_summary: Optional[str] = None
    total_cases: int = 0
    completed_cases: int = 0
    passed_cases: int = 0
    failed_cases: int = 0
    started_at: datetime
    finished_at: Optional[datetime] = None
    duration_ms: Optional[int] = None
    error_message: Optional[str] = None


class ScenarioSummary(BaseModel):
    name: str
    url: str = ""
    case_count: int = 0
    setup_count: int = 0
    teardown_count: int = 0
    warnings_count: int = 0
    has_expectations: bool = False
    parse_error: Optional[str] = None
    last_run: Optional[RunSummary] = None


class FactorView(BaseModel):
    label: str
    values: List[str] = Field(default_factory=list)


class FunctionView(BaseModel):
    name: str
    steps_count: int
    steps: List[StepView] = Field(default_factory=list)
    calls_functions: List[str] = Field(default_factory=list)
    used_in_patterns: List[str] = Field(default_factory=list)
    used_in_sections: List[str] = Field(default_factory=list)
    case_indices: List[int] = Field(default_factory=list)


class PatternExpansionView(BaseModel):
    index: int
    functions: List[str] = Field(default_factory=list)
    display: str
    summary: str
    case_indices: List[int] = Field(default_factory=list)


class PatternView(BaseModel):
    name: str
    expression: str
    referenced_functions: List[str] = Field(default_factory=list)
    expansion_count: int
    expansions: List[PatternExpansionView] = Field(default_factory=list)


class ScenarioDetail(BaseModel):
    name: str
    url: str
    warnings: List[str] = Field(default_factory=list)
    factor_metadata: List[FactorView] = Field(default_factory=list)
    setup_steps: List[StepView] = Field(default_factory=list)
    teardown_steps: List[StepView] = Field(default_factory=list)
    raw_setup_steps: List[StepView] = Field(default_factory=list)
    raw_teardown_steps: List[StepView] = Field(default_factory=list)
    main_items: List[MainItemView] = Field(default_factory=list)
    expectations_rules: List[ExpectationRuleView] = Field(default_factory=list)
    functions: List[FunctionView] = Field(default_factory=list)
    patterns: List[PatternView] = Field(default_factory=list)
    cases: List[CaseView] = Field(default_factory=list)
    mermaid_flow: str = ""
    raw_yaml: str = ""


class CaseResultView(BaseModel):
    id: int
    case_index: int
    case_id: str
    loop_label: str = ""
    params: Dict[str, str] = Field(default_factory=dict)
    expectations: List[Dict[str, Any]] = Field(default_factory=list)
    expectation_summaries: List[str] = Field(default_factory=list)
    steps_count: int = 0
    status: str
    failed_step: Optional[int] = None
    failed_action: Optional[str] = None
    error_message: Optional[str] = None
    screenshot_url: Optional[str] = None
    duration_ms: Optional[int] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None


class RunDetail(RunSummary):
    warnings: List[str] = Field(default_factory=list)
    cases: List[CaseResultView] = Field(default_factory=list)
    log_text: str = ""
    is_active: bool = False


class RunListResponse(BaseModel):
    active_run_id: Optional[int] = None
    runs: List[RunSummary] = Field(default_factory=list)


class RunCreateRequest(BaseModel):
    scenario: str
    case_ids: List[str] = Field(default_factory=list)
    only: Dict[str, str] = Field(default_factory=dict)


class CaseResultImport(BaseModel):
    case_index: int
    case_id: str
    loop_label: str = ""
    params: Dict[str, str] = Field(default_factory=dict)
    expectations: List[Dict[str, Any]] = Field(default_factory=list)
    steps_count: int = 0
    status: str = "passed"
    failed_step: Optional[int] = None
    failed_action: Optional[str] = None
    error_message: Optional[str] = None
    screenshot_path: Optional[str] = None
    duration_ms: Optional[int] = None


class RunImportRequest(BaseModel):
    scenario: str
    url: str = ""
    status: Optional[str] = None
    trigger: str = "import"
    filter_summary: Optional[str] = None
    warnings: List[str] = Field(default_factory=list)
    error_message: Optional[str] = None
    duration_ms: Optional[int] = None
    cases: List[CaseResultImport] = Field(default_factory=list)
