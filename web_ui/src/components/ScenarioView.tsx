import { Fragment, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Copy,
  Filter,
  Play,
  RotateCcw,
} from "lucide-react";
import type { CaseView, ScenarioDetail } from "../types";
import { FlowDiffViewer } from "./FlowDiffViewer";
import { ScenarioFlow } from "./ScenarioFlow";
const Tab = {
  TAB_STRUCTURE: "構成図",
  TAB_DEFINITION: "関数・パターン・期待値定義",
  TAB_EXECUTION: "ケース実行",
} as const;
type TabType = (typeof Tab)[keyof typeof Tab];
const TAB_LIST = Object.values(Tab);

interface ScenarioViewProps {
  detail: ScenarioDetail | null;
  loading: boolean;
  error: string | null;
  activeRunId: number | null;
  onStartRun: (payload: {
    scenario: string;
    case_ids?: string[];
    only?: Record<string, string>;
  }) => Promise<void>;
}

export function ScenarioView({
  detail,
  loading,
  error,
  activeRunId,
  onStartRun,
}: ScenarioViewProps) {
  const [factorFilters, setFactorFilters] = useState<Record<string, string>>(
    {}
  );
  const [searchText, setSearchText] = useState("");
  const [expandedCaseIndex, setExpandedCaseIndex] = useState<number | null>(
    null
  );
  const [launching, setLaunching] = useState(false);
  const [copiedFlow, setCopiedFlow] = useState(false);
  const [currentIdx, setCurrentIdx] = useState(0);
  const [selectedFunctionName, setSelectedFunctionName] = useState<
    string | null
  >(null);
  const [selectedPatternChoice, setSelectedPatternChoice] = useState<
    string | null
  >(null);
  const [activeTab, setActiveTab] = useState<TabType>(Tab.TAB_STRUCTURE);

  useEffect(() => {
    setFactorFilters({});
    setSearchText("");
    setExpandedCaseIndex(null);
    setCopiedFlow(false);
    setCurrentIdx(0);
    setSelectedFunctionName(detail?.functions?.[0]?.name ?? null);
    setSelectedPatternChoice(null);
  }, [detail?.name]);

  const activeFactorEntries = useMemo(
    () => Object.entries(factorFilters).filter(([, v]) => v !== ""),
    [factorFilters]
  );

  const filteredCases = useMemo<CaseView[]>(() => {
    if (!detail) return [];
    const q = searchText.trim().toLowerCase();
    return detail.cases.filter((c) => {
      for (const [k, v] of activeFactorEntries) {
        if ((c.params[k] ?? "") !== v) return false;
      }
      if (!q) return true;
      if (c.id.toLowerCase().includes(q)) return true;
      return c.expectation_summaries.some((s) => s.toLowerCase().includes(q));
    });
  }, [detail, activeFactorEntries, searchText]);

  const isFilteredByFactor =
    activeFactorEntries.length > 0 && !searchText.trim();
  const isFilteredWithSearch = Boolean(searchText.trim());
  const isBusy = activeRunId !== null || launching;

  async function handleRunAll() {
    if (!detail) return;
    setLaunching(true);
    try {
      await onStartRun({ scenario: detail.name });
    } finally {
      setLaunching(false);
    }
  }

  async function handleRunFiltered() {
    if (!detail || filteredCases.length === 0) return;
    setLaunching(true);
    try {
      if (isFilteredByFactor && !isFilteredWithSearch) {
        const only: Record<string, string> = {};
        for (const [k, v] of activeFactorEntries) {
          only[k] = v;
        }
        await onStartRun({ scenario: detail.name, only });
      } else {
        await onStartRun({
          scenario: detail.name,
          case_ids: filteredCases.map((c) => String(c.index)),
        });
      }
    } finally {
      setLaunching(false);
    }
  }

  async function handleRunSingleCase(caseIndex: number) {
    if (!detail) return;
    setLaunching(true);
    try {
      await onStartRun({
        scenario: detail.name,
        case_ids: [String(caseIndex)],
      });
    } finally {
      setLaunching(false);
    }
  }

  async function handleCopyMermaid() {
    if (!detail?.mermaid_flow) return;
    try {
      await navigator.clipboard.writeText(detail.mermaid_flow);
      setCopiedFlow(true);
      setTimeout(() => setCopiedFlow(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  }

  if (loading) {
    return (
      <div className="card empty-state">シナリオ詳細を読み込み中です...</div>
    );
  }

  if (error) {
    return (
      <div className="alert alert-danger">
        <AlertTriangle size={18} />
        <div>{error}</div>
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="card empty-state">
        左のサイドバーからシナリオ（`.yml`）を選択してください。
      </div>
    );
  }

  const hasFilter =
    activeFactorEntries.length > 0 || Boolean(searchText.trim());
  const patternsList = detail.patterns ?? [];
  const functionsList = detail.functions ?? [];
  const activeFunctionName =
    selectedFunctionName ?? functionsList[0]?.name ?? null;
  const activeFunction =
    functionsList.find((fn) => fn.name === activeFunctionName) ?? null;

  return (
    <div className="scenario-view">
      <div className="page-header">
        <div>
          <h1 className="page-title">{detail.name}</h1>
          <p className="page-subtitle">対象 URL: {detail.url}</p>
        </div>

        <div className="btn-group">
          {hasFilter && (
            <button
              type="button"
              className="btn"
              disabled={isBusy || filteredCases.length === 0}
              onClick={handleRunFiltered}
              title={
                activeRunId !== null
                  ? `Run #${activeRunId} が実行中です`
                  : "絞り込んだケースを実行"
              }
            >
              <Play size={15} />
              絞り込み結果を実行 ({filteredCases.length}件)
            </button>
          )}
          <button
            type="button"
            className="btn btn-primary"
            disabled={isBusy || detail.cases.length === 0}
            onClick={handleRunAll}
            title={
              activeRunId !== null
                ? `Run #${activeRunId} が実行中です`
                : "全ケースをブラウザで実行"
            }
          >
            <Play size={15} />
            {activeRunId !== null
              ? `他テスト実行中 (#${activeRunId})`
              : launching
              ? "起動中..."
              : `全ケースを実行 (${detail.cases.length}件)`}
          </button>
        </div>
      </div>

      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-label">展開テストケース数</div>
          <div className="kpi-value">{detail.cases.length}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Setup ステップ</div>
          <div className="kpi-value">{detail.setup_steps.length}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Expectations ルール</div>
          <div className="kpi-value">{detail.expectations_rules.length}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Teardown ステップ</div>
          <div className="kpi-value">{detail.teardown_steps.length}</div>
        </div>
      </div>

      {detail.warnings.length > 0 && (
        <div className="alert alert-warning">
          <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            <strong>検証ゼロ警告 ({detail.warnings.length}件)</strong>
            <ul style={{ margin: "4px 0 0 18px", padding: 0 }}>
              {detail.warnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          </div>
        </div>
      )}
      {/* タブ選択ボタン */}
      <div className="vflow-branch-tabs">
        {TAB_LIST.map((tabName) => {
          const isActive = tabName === activeTab;
          return (
            <button
              type="button"
              key={tabName}
              className={`vflow-branch-tab ${isActive ? "active" : ""}`}
              onClick={() => setActiveTab(tabName)}
            >
              <span className="mono">{tabName}</span>
            </button>
          );
        })}
      </div>

      {/* ケース実行 */}
      {activeTab === Tab.TAB_EXECUTION && (
        <div className="scenario-tab-panel scenario-tab-execution">
          <>
            <div className="card filter-bar">
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                  alignSelf: "center",
                  color: "#475569",
                  fontSize: 13,
                  fontWeight: 700,
                }}
              >
                <Filter size={15} />
                絞り込み
              </div>

              {detail.factor_metadata.map((factor) => (
                <div className="filter-field" key={factor.label}>
                  <label htmlFor={`filter-${factor.label}`}>
                    {factor.label}
                  </label>
                  <select
                    id={`filter-${factor.label}`}
                    value={factorFilters[factor.label] ?? ""}
                    onChange={(e) =>
                      setFactorFilters((prev) => ({
                        ...prev,
                        [factor.label]: e.target.value,
                      }))
                    }
                  >
                    <option value="">すべて</option>
                    {(factor.values ?? []).map((val) => (
                      <option key={val} value={val}>
                        {val}
                      </option>
                    ))}
                  </select>
                </div>
              ))}

              <div className="filter-field" style={{ flex: "1 1 200px" }}>
                <label htmlFor="case-search-input">
                  Case ID / 期待結果 検索
                </label>
                <input
                  id="case-search-input"
                  type="text"
                  placeholder="キーワードで検索..."
                  value={searchText}
                  onChange={(e) => setSearchText(e.target.value)}
                />
              </div>

              {hasFilter && (
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    setFactorFilters({});
                    setSearchText("");
                  }}
                >
                  <RotateCcw size={13} />
                  リセット
                </button>
              )}
            </div>
            <div className="card table-wrap">
              {filteredCases.length === 0 ? (
                <div className="empty-state">
                  条件に一致するテストケースはありません。
                </div>
              ) : (
                <>
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th style={{ width: 38 }} />
                        <th>#</th>
                        <th>Case ID</th>
                        <th>パラメータ</th>
                        <th>期待結果</th>
                        <th>手順数</th>
                        <th style={{ textAlign: "right" }}>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredCases.map((c) => {
                        const isOpen = expandedCaseIndex === c.index;
                        return (
                          <Fragment key={c.index}>
                            <tr>
                              <td>
                                <button
                                  type="button"
                                  className="icon-btn"
                                  aria-label="手順を展開"
                                  onClick={() =>
                                    setExpandedCaseIndex(
                                      isOpen ? null : c.index
                                    )
                                  }
                                >
                                  {isOpen ? (
                                    <ChevronDown size={16} />
                                  ) : (
                                    <ChevronRight size={16} />
                                  )}
                                </button>
                              </td>
                              <td className="mono">{c.index}</td>
                              <td className="mono" style={{ fontSize: 12 }}>
                                {c.id}
                              </td>
                              <td>
                                <div
                                  style={{
                                    display: "flex",
                                    flexWrap: "wrap",
                                    gap: 4,
                                  }}
                                >
                                  {Object.entries(c.params).map(([k, v]) => (
                                    <span className="chip" key={k}>
                                      <span>{k}:</span>
                                      <strong>{v}</strong>
                                    </span>
                                  ))}
                                </div>
                              </td>
                              <td>
                                {c.expectation_summaries.length === 0 ? (
                                  <span style={{ color: "#94a3b8" }}>
                                    (なし)
                                  </span>
                                ) : (
                                  <div
                                    style={{
                                      display: "flex",
                                      flexDirection: "column",
                                      gap: 3,
                                    }}
                                  >
                                    {c.expectation_summaries.map((s, idx) => (
                                      <span key={idx} style={{ fontSize: 12 }}>
                                        • {s}
                                      </span>
                                    ))}
                                  </div>
                                )}
                              </td>
                              <td>{c.steps_count}</td>
                              <td
                                style={{
                                  textAlign: "right",
                                  whiteSpace: "nowrap",
                                }}
                              >
                                <button
                                  type="button"
                                  className="btn btn-sm"
                                  disabled={isBusy}
                                  onClick={() => handleRunSingleCase(c.index)}
                                >
                                  <Play size={12} />
                                  単体実行
                                </button>
                              </td>
                            </tr>
                            {isOpen && (
                              <tr className="case-detail-row">
                                <td colSpan={7}>
                                  <strong>
                                    確定ステップ ({c.steps.length}件)
                                  </strong>
                                  <div className="step-list">
                                    {c.steps.map((st) => (
                                      <div
                                        key={st.index}
                                        className={`step-item ${
                                          st.action === "assert"
                                            ? "is-assert"
                                            : st.action === "save"
                                            ? "is-save"
                                            : ""
                                        }`}
                                      >
                                        <span className="step-num">
                                          #{st.index}
                                        </span>
                                        <span className="step-action-tag">
                                          {st.action}
                                        </span>
                                        <span>{st.summary}</span>
                                      </div>
                                    ))}
                                  </div>
                                </td>
                              </tr>
                            )}
                          </Fragment>
                        );
                      })}
                    </tbody>
                  </table>
                </>
              )}
            </div>
          </>
        </div>
      )}

      {activeTab === Tab.TAB_STRUCTURE && (
        <div className="scenario-tab-panel scenario-tab-structure">
          <>
            <div className="diff-area">
              <div className="diff-area-header">
                <span className="diff-area-title">
                  ケース間のフロー差分比較
                </span>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() =>
                    setCurrentIdx((prev) => (prev + 1) % filteredCases.length)
                  }
                >
                  <Play size={12} />
                  次のケースを比較
                </button>
              </div>
              <FlowDiffViewer
                leftSteps={
                  filteredCases[currentIdx % filteredCases.length].steps
                }
                rightSteps={
                  filteredCases[(currentIdx + 1) % filteredCases.length].steps
                }
                leftTitle={`Case ${
                  filteredCases[currentIdx % filteredCases.length].index
                }: ${filteredCases[currentIdx % filteredCases.length].id}`}
                rightTitle={`Case ${
                  filteredCases[(currentIdx + 1) % filteredCases.length].index
                }: ${
                  filteredCases[(currentIdx + 1) % filteredCases.length].id
                }`}
              />
            </div>
            <ScenarioFlow detail={detail} />

            <div className="card card-pad">
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  marginBottom: 10,
                }}
              >
                <h3 style={{ margin: 0, fontSize: 15 }}>
                  Mermaid フロー図ソース
                </h3>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={handleCopyMermaid}
                >
                  <Copy size={13} />
                  {copiedFlow ? "コピーしました" : "コピー"}
                </button>
              </div>
              <pre className="code-block">{detail.mermaid_flow}</pre>
            </div>
          </>
        </div>
      )}

      {activeTab === Tab.TAB_DEFINITION && (
        <div className="scenario-tab-panel scenario-tab-definition">
          <>
            <div
              style={{
                display: "flex",
                flexDirection: "column",
                gap: 16,
                marginTop: 20,
              }}
            >
              <div className="fp-grid">
                <div className="card card-pad">
                  <div
                    className="fp-pattern-header"
                    style={{ marginBottom: 10 }}
                  >
                    <h3 style={{ margin: 0, fontSize: 15 }}>
                      Patterns ({patternsList.length}件)
                    </h3>
                    <span style={{ fontSize: 12, color: "#64748b" }}>
                      展開行クリックで右側の Function を表示
                    </span>
                  </div>
                  {patternsList.length === 0 ? (
                    <div style={{ color: "#64748b", fontSize: 13 }}>
                      `Patterns:` は定義されていません。
                    </div>
                  ) : (
                    <div className="fp-pattern-list">
                      {patternsList.map((pat) => (
                        <div className="fp-pattern-box" key={pat.name}>
                          <div className="fp-pattern-header">
                            <strong className="mono" style={{ fontSize: 13.5 }}>
                              {pat.name}
                            </strong>
                            <code className="fp-expr-code">
                              {pat.expression}
                            </code>
                          </div>
                          <div className="fp-exp-list">
                            {pat.expansions.map((exp) => {
                              const choiceKey = `${pat.name}:${exp.index}`;
                              const isSelected =
                                selectedPatternChoice === choiceKey;
                              return (
                                <button
                                  type="button"
                                  key={exp.index}
                                  className={`fp-exp-btn ${
                                    isSelected ? "active" : ""
                                  }`}
                                  onClick={() => {
                                    setSelectedPatternChoice(choiceKey);
                                    setSelectedFunctionName(
                                      exp.functions.length > 0
                                        ? exp.functions[0]
                                        : "__skip__"
                                    );
                                  }}
                                >
                                  <div className="fp-exp-top">
                                    <div className="fp-exp-seq">
                                      <span
                                        className="mono"
                                        style={{
                                          fontSize: 12,
                                          color: "#64748b",
                                        }}
                                      >
                                        #{exp.index}
                                      </span>
                                      {exp.functions.length === 0 ? (
                                        <span className="fp-seq-chip is-skip">
                                          (スキップ)
                                        </span>
                                      ) : (
                                        exp.functions.map((fnName, fIdx) => (
                                          <Fragment key={`${fnName}-${fIdx}`}>
                                            {fIdx > 0 && (
                                              <span
                                                style={{
                                                  color: "#64748b",
                                                  fontSize: 12,
                                                }}
                                              >
                                                →
                                              </span>
                                            )}
                                            <span
                                              className="fp-seq-chip"
                                              onClick={(e) => {
                                                e.stopPropagation();
                                                setSelectedPatternChoice(
                                                  choiceKey
                                                );
                                                setSelectedFunctionName(fnName);
                                              }}
                                            >
                                              {fnName}
                                            </span>
                                          </Fragment>
                                        ))
                                      )}
                                    </div>
                                    <span className="chip">
                                      <span>ケース:</span>
                                      <strong>
                                        {exp.case_indices.length > 0
                                          ? exp.case_indices
                                              .map((i) => `#${i}`)
                                              .join(", ")
                                          : "なし"}
                                      </strong>
                                    </span>
                                  </div>
                                  <div className="fp-exp-summary">
                                    {exp.summary}
                                  </div>
                                </button>
                              );
                            })}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="card card-pad">
                  <div
                    className="fp-pattern-header"
                    style={{ marginBottom: 10 }}
                  >
                    <h3 style={{ margin: 0, fontSize: 15 }}>
                      Functions ({functionsList.length}件)
                    </h3>
                    <span style={{ fontSize: 12, color: "#64748b" }}>
                      操作定義・使用箇所
                    </span>
                  </div>
                  {functionsList.length === 0 ? (
                    <div style={{ color: "#64748b", fontSize: 13 }}>
                      `Functions:` は定義されていません。
                    </div>
                  ) : (
                    <>
                      <div className="fp-fn-pills">
                        {functionsList.map((fn) => (
                          <button
                            type="button"
                            key={fn.name}
                            className={`fp-fn-pill ${
                              activeFunctionName === fn.name ? "active" : ""
                            }`}
                            onClick={() => {
                              setSelectedFunctionName(fn.name);
                              setSelectedPatternChoice(null);
                            }}
                          >
                            {fn.name}
                          </button>
                        ))}
                      </div>

                      {activeFunctionName === "__skip__" ? (
                        <div className="fp-pattern-box">
                          <strong className="mono">(スキップ)</strong>
                          <div style={{ fontSize: 12.5, color: "#475569" }}>
                            0回繰り返し（`{"{0,1}"}`
                            などのスキップ分岐）です。このパターン分岐では関数を実行せず次の手順へ進みます。
                          </div>
                        </div>
                      ) : activeFunction ? (
                        <div>
                          <div
                            className="fp-pattern-header"
                            style={{ marginBottom: 8 }}
                          >
                            <strong className="mono" style={{ fontSize: 14 }}>
                              {activeFunction.name} (
                              {activeFunction.steps_count}ステップ)
                            </strong>
                            <div
                              style={{
                                display: "flex",
                                flexWrap: "wrap",
                                gap: 4,
                              }}
                            >
                              {activeFunction.used_in_patterns.map((p) => (
                                <span className="chip" key={`pat-${p}`}>
                                  <span>Pattern:</span>
                                  <strong>{p}</strong>
                                </span>
                              ))}
                              {activeFunction.used_in_sections.map((sec) => (
                                <span className="chip" key={`sec-${sec}`}>
                                  <span>参照:</span>
                                  <strong>{sec}</strong>
                                </span>
                              ))}
                              {activeFunction.case_indices.length > 0 && (
                                <span className="chip">
                                  <span>ケース:</span>
                                  <strong>
                                    {activeFunction.case_indices
                                      .map((i) => `#${i}`)
                                      .join(", ")}
                                  </strong>
                                </span>
                              )}
                            </div>
                          </div>
                          <div className="step-list">
                            {activeFunction.steps.map((st) => (
                              <div
                                key={st.index}
                                className={`step-item ${
                                  st.action === "assert"
                                    ? "is-assert"
                                    : st.action === "save"
                                    ? "is-save"
                                    : st.action === "call"
                                    ? "is-call"
                                    : ""
                                }`}
                              >
                                <span className="step-num">#{st.index}</span>
                                <span className="step-action-tag">
                                  {st.action}
                                </span>
                                <span>{st.summary}</span>
                              </div>
                            ))}
                          </div>
                        </div>
                      ) : null}
                    </>
                  )}
                </div>
              </div>

              <div className="card card-pad">
                <h3 style={{ margin: "0 0 10px", fontSize: 15 }}>
                  Expectations ルール ({detail.expectations_rules.length}件)
                </h3>
                {detail.expectations_rules.length === 0 ? (
                  <div style={{ color: "#64748b", fontSize: 13 }}>
                    トップレベル `Expectations:`
                    は定義されていません（インライン `expect:` / `assert:`
                    が各ケースに含まれます）。
                  </div>
                ) : (
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>at (チェックポイント)</th>
                          <th>when (適用条件)</th>
                          <th>検証内容</th>
                        </tr>
                      </thead>
                      <tbody>
                        {detail.expectations_rules.map((rule, idx) => (
                          <tr key={idx}>
                            <td className="mono">{rule.at || "(末尾)"}</td>
                            <td>
                              {rule.when ? (
                                <div
                                  style={{
                                    display: "flex",
                                    flexWrap: "wrap",
                                    gap: 4,
                                  }}
                                >
                                  {Object.entries(rule.when).map(([k, v]) => (
                                    <span className="chip" key={k}>
                                      <span>{k}:</span>
                                      <strong>
                                        {Array.isArray(v)
                                          ? v.join(" | ")
                                          : String(v)}
                                      </strong>
                                    </span>
                                  ))}
                                </div>
                              ) : (
                                <span style={{ color: "#64748b" }}>
                                  (全ケース)
                                </span>
                              )}
                            </td>
                            <td>{rule.summary}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              <div className="card card-pad">
                <h3 style={{ margin: "0 0 10px", fontSize: 15 }}>
                  Setup / Teardown ステップ
                </h3>
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))",
                    gap: 16,
                  }}
                >
                  <div>
                    <div
                      style={{ fontWeight: 700, fontSize: 13, marginBottom: 6 }}
                    >
                      Setup ({detail.setup_steps.length})
                    </div>
                    {detail.setup_steps.length === 0 ? (
                      <div style={{ fontSize: 13, color: "#64748b" }}>
                        (なし)
                      </div>
                    ) : (
                      <div className="step-list">
                        {detail.setup_steps.map((st) => (
                          <div className="step-item" key={st.index}>
                            <span className="step-num">#{st.index}</span>
                            <span className="step-action-tag">{st.action}</span>
                            <span>{st.summary}</span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  <div>
                    <div
                      style={{ fontWeight: 700, fontSize: 13, marginBottom: 6 }}
                    >
                      Teardown ({detail.teardown_steps.length})
                    </div>
                    {detail.teardown_steps.length === 0 ? (
                      <div style={{ fontSize: 13, color: "#64748b" }}>
                        (なし)
                      </div>
                    ) : (
                      <div className="step-list">
                        {detail.teardown_steps.map((st) => (
                          <div className="step-item" key={st.index}>
                            <span className="step-num">#{st.index}</span>
                            <span className="step-action-tag">{st.action}</span>
                            <span>{st.summary}</span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </>
        </div>
      )}
    </div>
  );
}
