export interface StepView {
  index: number;
  action: string;
  summary: string;
  target: unknown;
  value: unknown;
  second: number;
  func?: string;
  pattern?: string;
  label?: string;
  when?: Record<string, unknown> | null;
  assert_spec: Record<string, unknown>;
  save_spec: Record<string, unknown>;
}

export interface ExpectationRuleView {
  at: string;
  when: Record<string, unknown> | null;
  assert_spec: Record<string, unknown>;
  summary: string;
}

export interface PatternBindingView {
  pattern: string;
  label: string;
  expansion_index: number;
  functions: string[];
  display: string;
}

export interface CaseView {
  index: number;
  id: string;
  loop_label: string;
  params: Record<string, string>;
  steps_count: number;
  expectations: Record<string, unknown>[];
  expectation_summaries: string[];
  pattern_bindings?: PatternBindingView[];
  called_functions?: string[];
  steps: StepView[];
}

export interface RunSummary {
  id: number;
  scenario: string;
  url: string;
  status: string;
  trigger: string;
  filter_summary: string | null;
  total_cases: number;
  completed_cases: number;
  passed_cases: number;
  failed_cases: number;
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  error_message: string | null;
}

export interface ScenarioSummary {
  name: string;
  url: string;
  case_count: number;
  setup_count: number;
  teardown_count: number;
  warnings_count: number;
  has_expectations: boolean;
  parse_error: string | null;
  last_run: RunSummary | null;
}

export interface FactorMetadata {
  label: string;
  values: string[];
}

export interface FunctionView {
  name: string;
  steps_count: number;
  steps: StepView[];
  calls_functions: string[];
  used_in_patterns: string[];
  used_in_sections: string[];
  case_indices: number[];
}

export interface PatternExpansionView {
  index: number;
  functions: string[];
  display: string;
  summary: string;
  case_indices: number[];
}

export interface PatternView {
  name: string;
  expression: string;
  referenced_functions: string[];
  expansion_count: number;
  expansions: PatternExpansionView[];
}

export interface MainItemView {
  index: number;
  kind: "step" | "loop";
  label: string;
  step: StepView | null;
  steps: StepView[];
}

export interface ScenarioDetail {
  name: string;
  url: string;
  warnings: string[];
  factor_metadata: FactorMetadata[];
  setup_steps: StepView[];
  teardown_steps: StepView[];
  raw_setup_steps?: StepView[];
  raw_teardown_steps?: StepView[];
  main_items?: MainItemView[];
  expectations_rules: ExpectationRuleView[];
  functions?: FunctionView[];
  patterns?: PatternView[];
  cases: CaseView[];
  mermaid_flow: string;
  raw_yaml?: string;
}

export interface CaseResultView {
  id: number;
  case_index: number;
  case_id: string;
  loop_label: string;
  params: Record<string, string>;
  expectations: Record<string, unknown>[];
  expectation_summaries: string[];
  steps_count: number;
  status: string;
  failed_step: number | null;
  failed_action: string | null;
  error_message: string | null;
  screenshot_url: string | null;
  duration_ms: number | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface RunDetail extends RunSummary {
  warnings: string[];
  cases: CaseResultView[];
  log_text: string;
  is_active: boolean;
}

export interface RunListResponse {
  active_run_id: number | null;
  runs: RunSummary[];
}

export interface RunCreateRequest {
  scenario: string;
  case_ids?: string[];
  only?: Record<string, string>;
}

export interface HealthResponse {
  status: string;
  active_run_id: number | null;
  database: string;
}
