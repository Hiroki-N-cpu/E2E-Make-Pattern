import { Fragment, useEffect, useMemo, useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Flag,
  GitBranch,
  Layers,
  Repeat,
  Workflow,
} from "lucide-react";
import type {
  ExpectationRuleView,
  FunctionView,
  PatternExpansionView,
  PatternView,
  ScenarioDetail,
  StepView,
} from "../types";
import { FlowDiffViewer } from "./FlowDiffViewer";

interface ScenarioFlowProps {
  detail: ScenarioDetail;
}

type FlowSegment =
  | { kind: "plain"; slotKey: string; steps: StepView[] }
  | { kind: "single"; slotKey: string; step: StepView };

function isSpecialFlowStep(st: StepView): boolean {
  if (st.action === "call" || st.action === "checkpoint") return true;
  if (Array.isArray(st.target) && st.target.length > 1) return true;
  if (Array.isArray(st.value) && st.value.length > 1) return true;
  return false;
}

function groupStepsIntoSegments(steps: StepView[], scopePrefix: string): FlowSegment[] {
  const segments: FlowSegment[] = [];
  let plainBuf: StepView[] = [];
  let plainStartIdx = 0;

  const flushPlain = () => {
    if (plainBuf.length > 0) {
      segments.push({
        kind: "plain",
        slotKey: `${scopePrefix}-plain-${plainStartIdx}`,
        steps: plainBuf,
      });
      plainBuf = [];
    }
  };

  steps.forEach((st, idx) => {
    if (isSpecialFlowStep(st)) {
      flushPlain();
      segments.push({
        kind: "single",
        slotKey: `${scopePrefix}-step-${idx + 1}`,
        step: st,
      });
    } else {
      if (plainBuf.length === 0) {
        plainStartIdx = idx + 1;
      }
      plainBuf.push(st);
    }
  });
  flushPlain();
  return segments;
}

function extractArrayMeta(st: StepView): {
  paramKey: string;
  choices: string[];
  mode: "target" | "value";
  targetLabel: string;
} {
  const isMultiTarget = Array.isArray(st.target) && st.target.length > 1;
  const isMultiValue = Array.isArray(st.value) && st.value.length > 1;
  const targetLabel = Array.isArray(st.target)
    ? String(st.target[0] ?? "")
    : String(st.target ?? "");

  if (isMultiTarget && !isMultiValue) {
    return {
      paramKey: st.label || `${st.action}_target`,
      choices: (st.target as unknown[]).map(String),
      mode: "target",
      targetLabel,
    };
  }
  return {
    paramKey: st.label || targetLabel || `${st.action}_value`,
    choices: (Array.isArray(st.value) ? st.value : []).map(String),
    mode: "value",
    targetLabel,
  };
}

function formatConcreteChoiceSummary(
  st: StepView,
  chosen: string,
  mode: "target" | "value",
  targetLabel: string
): string {
  if (mode === "target") {
    if (st.action === "click") return `「${chosen}」をクリック`;
    if (st.action === "dblclick") return `「${chosen}」をダブルクリック`;
    return `${st.action} (${chosen})`;
  }
  if (st.action === "input") return `${targetLabel} に「${chosen}」を入力`;
  if (st.action === "select") return `${targetLabel} で「${chosen}」を選択`;
  return `${targetLabel}: ${chosen}`;
}

function whenMatches(
  when: Record<string, unknown> | null,
  params: Record<string, string>
): boolean {
  if (!when) return true;
  for (const [k, expected] of Object.entries(when)) {
    const actual = params[k];
    if (actual === undefined) return false;
    const allowed = Array.isArray(expected)
      ? expected.map(String)
      : [String(expected)];
    if (!allowed.includes(actual)) return false;
  }
  return true;
}

function stepItemClass(action: string): string {
  if (action === "assert") return "step-item is-assert";
  if (action === "save") return "step-item is-save";
  if (action === "call") return "step-item is-call";
  return "step-item";
}

export function ScenarioFlow({ detail }: ScenarioFlowProps) {
  const [selectedExpBySlot, setSelectedExpBySlot] = useState<Record<string, number>>({});
  const [compareExpBySlot, setCompareExpBySlot] = useState<Record<string, number>>({});
  const [singleViewBySlot, setSingleViewBySlot] = useState<Record<string, boolean>>({});
  const [selectedChoiceBySlot, setSelectedChoiceBySlot] = useState<Record<string, string>>({});
  const [expandedFuncSlots, setExpandedFuncSlots] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setSelectedExpBySlot({});
    setCompareExpBySlot({});
    setSingleViewBySlot({});
    setSelectedChoiceBySlot({});
    setExpandedFuncSlots({});
  }, [detail.name]);

  const functionsByName = useMemo<Record<string, FunctionView>>(() => {
    const map: Record<string, FunctionView> = {};
    for (const fn of detail.functions ?? []) {
      map[fn.name] = fn;
    }
    return map;
  }, [detail.functions]);

  const patternsByName = useMemo<Record<string, PatternView>>(() => {
    const map: Record<string, PatternView> = {};
    for (const pat of detail.patterns ?? []) {
      map[pat.name] = pat;
    }
    return map;
  }, [detail.patterns]);

  const expectationsRules = detail.expectations_rules ?? [];

  function renderStepItem(st: StepView, key: string | number) {
    return (
      <div key={key} className={stepItemClass(st.action)}>
        <span className="step-num">#{st.index}</span>
        <span className="step-action-tag">{st.action}</span>
        <span>{st.summary}</span>
      </div>
    );
  }

  function collectExpansionSteps(exp: PatternExpansionView): StepView[] {
    const rawSteps: StepView[] = [];
    const appendFunc = (fnName: string, visited: Set<string>) => {
      if (visited.has(fnName)) return;
      const fnDef = functionsByName[fnName];
      if (!fnDef) return;
      const nextVisited = new Set(visited);
      nextVisited.add(fnName);
      for (const step of fnDef.steps) {
        if (step.action === "call" && step.func) {
          appendFunc(step.func, nextVisited);
        } else {
          rawSteps.push(step);
        }
      }
    };
    for (const fnName of exp.functions) {
      appendFunc(fnName, new Set());
    }
    return rawSteps.map((st, idx) => ({ ...st, index: idx + 1 }));
  }

  function renderFunctionSteps(fnName: string, visited: Set<string>) {
    const fnDef = functionsByName[fnName];
    if (!fnDef) {
      return (
        <div style={{ fontSize: 12.5, color: "#64748b" }}>
          関数 `{fnName}` の定義が見つかりません。
        </div>
      );
    }
    if (fnDef.steps.length === 0) {
      return (
        <div style={{ fontSize: 12.5, color: "#64748b" }}>
          （操作ステップなし）
        </div>
      );
    }

    const nextVisited = new Set(visited);
    nextVisited.add(fnName);

    return (
      <div className="step-list">
        {fnDef.steps.map((st) => {
          if (st.action === "call" && st.func && !nextVisited.has(st.func)) {
            return (
              <div key={st.index} className="vflow-nested-call">
                {renderStepItem(st, `${fnName}-${st.index}`)}
                <div className="vflow-nested-body">
                  {renderFunctionSteps(st.func, nextVisited)}
                </div>
              </div>
            );
          }
          return renderStepItem(st, `${fnName}-${st.index}`);
        })}
      </div>
    );
  }

  function renderRulesBlock(rules: ExpectationRuleView[], previewParams: Record<string, string>) {
    if (rules.length === 0) {
      return (
        <div style={{ fontSize: 12, color: "#64748b", marginTop: 6 }}>
          一致する Expectations ルールはありません。
        </div>
      );
    }
    return (
      <div className="vflow-rules-list">
        {rules.map((rule, idx) => {
          const matched = whenMatches(rule.when, previewParams);
          return (
            <div
              key={idx}
              className={`vflow-rule-row ${matched ? "is-matched" : "is-unmatched"}`}
            >
              <div className="vflow-rule-top">
                <span className={`vflow-match-badge ${matched ? "is-matched" : ""}`}>
                  {matched ? (
                    <>
                      <CheckCircle2 size={12} />
                      <span>選択中に一致</span>
                    </>
                  ) : (
                    <span>他条件で評価</span>
                  )}
                </span>
                {rule.when ? (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                    {Object.entries(rule.when).map(([k, v]) => (
                      <span className="chip" key={k}>
                        <span>{k}:</span>
                        <strong>{Array.isArray(v) ? v.join(" | ") : String(v)}</strong>
                      </span>
                    ))}
                  </div>
                ) : (
                  <span className="chip">全ケース共通</span>
                )}
              </div>
              <div style={{ fontSize: 12.5 }}>{rule.summary}</div>
            </div>
          );
        })}
      </div>
    );
  }

  function computePreviewParams(steps: StepView[], scopePrefix: string): Record<string, string> {
    const params: Record<string, string> = {};
    const usedPatternKeys = new Set<string>();

    const assignUnique = (base: string): string => {
      if (!usedPatternKeys.has(base)) {
        usedPatternKeys.add(base);
        return base;
      }
      let i = 2;
      while (usedPatternKeys.has(`${base}_${i}`)) i += 1;
      const name = `${base}_${i}`;
      usedPatternKeys.add(name);
      return name;
    };

    steps.forEach((st, idx) => {
      const slotKey = `${scopePrefix}-step-${idx + 1}`;
      if (st.action === "call" && st.pattern) {
        const pat = patternsByName[st.pattern];
        if (!pat || pat.expansions.length === 0) return;
        const selectedIdx = selectedExpBySlot[slotKey] ?? pat.expansions[0].index;
        const exp =
          pat.expansions.find((e) => e.index === selectedIdx) ?? pat.expansions[0];
        const key = assignUnique(st.label || st.pattern);
        params[key] = exp.display;
      } else if (
        (Array.isArray(st.target) && st.target.length > 1) ||
        (Array.isArray(st.value) && st.value.length > 1)
      ) {
        const meta = extractArrayMeta(st);
        if (meta.choices.length > 0) {
          const key = assignUnique(meta.paramKey);
          params[key] = selectedChoiceBySlot[slotKey] ?? meta.choices[0];
        }
      }
    });

    return params;
  }

  function renderSegmentNode(
    seg: FlowSegment,
    previewParams: Record<string, string>
  ) {
    if (seg.kind === "plain") {
      return (
        <div className="vflow-node">
          <div className="vflow-node-header">
            <span className="vflow-node-title">操作ステップ ({seg.steps.length}件)</span>
          </div>
          <div className="step-list">
            {seg.steps.map((st) => renderStepItem(st, st.index))}
          </div>
        </div>
      );
    }

    const st = seg.step;
    const slotKey = seg.slotKey;

    if (st.action === "call" && st.pattern) {
      const pat = patternsByName[st.pattern];
      const expansions = pat?.expansions ?? [];
      const activeExpIdx =
        selectedExpBySlot[slotKey] ?? expansions[0]?.index ?? 1;
      const activeExp =
        expansions.find((e) => e.index === activeExpIdx) ?? expansions[0];

      return (
        <div className="vflow-node is-pattern">
          <div className="vflow-node-header">
            <div className="vflow-node-title-wrap">
              <GitBranch size={15} className="vflow-icon-pattern" />
              <span className="vflow-node-title">Pattern: {st.pattern}</span>
              {st.label && (
                <span className="chip">
                  <span>label:</span>
                  <strong>{st.label}</strong>
                </span>
              )}
            </div>
            {pat && <code className="fp-expr-code">{pat.expression}</code>}
          </div>

          {expansions.length > 0 && (
            <>
              <div className="vflow-branch-tabs">
                {expansions.map((exp) => {
                  const isActive = exp.index === activeExp?.index;
                  return (
                    <button
                      type="button"
                      key={exp.index}
                      className={`vflow-branch-tab ${isActive ? "active" : ""}`}
                      onClick={() =>
                        setSelectedExpBySlot((prev) => ({
                          ...prev,
                          [slotKey]: exp.index,
                        }))
                      }
                    >
                      <span className="mono">#{exp.index}</span>
                      <span>{exp.display}</span>
                    </button>
                  );
                })}
              </div>

              {activeExp && (() => {
                const compareDefault =
                  expansions.find((e) => e.index !== activeExp.index) ?? activeExp;
                const compareIdx = compareExpBySlot[slotKey] ?? compareDefault.index;
                const compareExp =
                  expansions.find((e) => e.index === compareIdx) ?? compareDefault;
                const showDiff =
                  expansions.length >= 2 && !singleViewBySlot[slotKey];

                return (
                  <div className="vflow-embedded-box">
                    {showDiff ? (
                      <>
                        <div className="diff-area-header">
                          <label className="vflow-compare-select">
                            <span>比較対象:</span>
                            <select
                              value={compareExp.index}
                              onChange={(e) =>
                                setCompareExpBySlot((prev) => ({
                                  ...prev,
                                  [slotKey]: Number(e.target.value),
                                }))
                              }
                            >
                              {expansions.map((exp) => (
                                <option key={exp.index} value={exp.index}>
                                  #{exp.index} {exp.display}
                                </option>
                              ))}
                            </select>
                          </label>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() =>
                              setSingleViewBySlot((prev) => ({
                                ...prev,
                                [slotKey]: true,
                              }))
                            }
                          >
                            単体表示
                          </button>
                        </div>
                        <FlowDiffViewer
                          leftSteps={collectExpansionSteps(activeExp)}
                          rightSteps={collectExpansionSteps(compareExp)}
                          leftTitle={`#${activeExp.index} ${activeExp.display}`}
                          rightTitle={`#${compareExp.index} ${compareExp.display}`}
                          hideLineNumbers={true}
                        />
                      </>
                    ) : (
                      <>
                        {expansions.length >= 2 && (
                          <div className="diff-area-header">
                            <span style={{ fontSize: 12, color: "#64748b" }}>
                              選択中の分岐のみ表示
                            </span>
                            <button
                              type="button"
                              className="btn btn-sm"
                              onClick={() =>
                                setSingleViewBySlot((prev) => ({
                                  ...prev,
                                  [slotKey]: false,
                                }))
                              }
                            >
                              分岐を比較
                            </button>
                          </div>
                        )}
                        {activeExp.functions.length === 0 ? (
                          <div className="vflow-skip-note">
                            <strong>(スキップ)</strong> — この分岐では追加手順を実行しません。
                          </div>
                        ) : activeExp.functions.length === 1 ? (
                          <>
                            <div className="vflow-embedded-fn-title">
                              <Workflow size={13} />
                              <span className="mono">{activeExp.functions[0]}</span>
                              <span className="vflow-muted-count">
                                ({functionsByName[activeExp.functions[0]]?.steps_count ?? 0}ステップ)
                              </span>
                            </div>
                            {renderFunctionSteps(activeExp.functions[0], new Set())}
                          </>
                        ) : (
                          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                            {activeExp.functions.map((fnName, idx) => (
                              <div key={`${fnName}-${idx}`} className="vflow-seq-fn-block">
                                <div className="vflow-embedded-fn-title">
                                  <Workflow size={13} />
                                  <span className="mono">
                                    {idx + 1}. {fnName}
                                  </span>
                                  <span className="vflow-muted-count">
                                    ({functionsByName[fnName]?.steps_count ?? 0}ステップ)
                                  </span>
                                </div>
                                {renderFunctionSteps(fnName, new Set())}
                              </div>
                            ))}
                          </div>
                        )}
                      </>
                    )}

                    <div className="vflow-node-footer">
                      <span className="chip">
                        <span>該当ケース:</span>
                        <strong>
                          {activeExp.case_indices.length > 0
                            ? activeExp.case_indices.map((i) => `#${i}`).join(", ")
                            : "なし"}
                        </strong>
                      </span>
                    </div>
                  </div>
                );
              })()}
            </>
          )}
        </div>
      );
    }

    if (st.action === "call" && st.func) {
      const fnDef = functionsByName[st.func];
      const isExpanded = Boolean(expandedFuncSlots[slotKey]);
      return (
        <div className="vflow-node is-func">
          <div className="vflow-node-header">
            <div className="vflow-node-title-wrap">
              <Workflow size={15} className="vflow-icon-func" />
              <span className="vflow-node-title">Function: {st.func}</span>
              <span className="vflow-muted-count">
                ({fnDef?.steps_count ?? 0}ステップ)
              </span>
            </div>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() =>
                setExpandedFuncSlots((prev) => ({
                  ...prev,
                  [slotKey]: !prev[slotKey],
                }))
              }
            >
              {isExpanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
              {isExpanded ? "折りたたむ" : "ステップを表示"}
            </button>
          </div>
          {isExpanded && (
            <div style={{ marginTop: 8 }}>
              {renderFunctionSteps(st.func, new Set())}
            </div>
          )}
        </div>
      );
    }

    if (
      (Array.isArray(st.target) && st.target.length > 1) ||
      (Array.isArray(st.value) && st.value.length > 1)
    ) {
      const meta = extractArrayMeta(st);
      const activeChoice = selectedChoiceBySlot[slotKey] ?? meta.choices[0] ?? "";
      return (
        <div className="vflow-node is-array">
          <div className="vflow-node-header">
            <div className="vflow-node-title-wrap">
              <Layers size={15} className="vflow-icon-array" />
              <span className="vflow-node-title">
                選択肢展開: {meta.targetLabel || st.action}
              </span>
              {st.label && (
                <span className="chip">
                  <span>label:</span>
                  <strong>{st.label}</strong>
                </span>
              )}
            </div>
            <span className="step-action-tag">{st.action}</span>
          </div>

          <div className="vflow-branch-tabs">
            {meta.choices.map((choice) => (
              <button
                type="button"
                key={choice}
                className={`vflow-branch-tab ${activeChoice === choice ? "active" : ""}`}
                onClick={() =>
                  setSelectedChoiceBySlot((prev) => ({
                    ...prev,
                    [slotKey]: choice,
                  }))
                }
              >
                {choice}
              </button>
            ))}
          </div>

          <div className="step-list" style={{ marginTop: 8 }}>
            <div className={stepItemClass(st.action)}>
              <span className="step-num">#{st.index}</span>
              <span className="step-action-tag">{st.action}</span>
              <span>
                {formatConcreteChoiceSummary(
                  st,
                  activeChoice,
                  meta.mode,
                  meta.targetLabel
                )}
              </span>
            </div>
          </div>
        </div>
      );
    }

    if (st.action === "checkpoint") {
      const cpName = String(st.target ?? "");
      const matchingRules = expectationsRules.filter((r) => r.at === cpName);
      return (
        <div className="vflow-node is-checkpoint">
          <div className="vflow-node-header">
            <div className="vflow-node-title-wrap">
              <Flag size={15} className="vflow-icon-checkpoint" />
              <span className="vflow-node-title">checkpoint: {cpName}</span>
            </div>
            <span className="chip">Expectations {matchingRules.length}件</span>
          </div>
          {renderRulesBlock(matchingRules, previewParams)}
        </div>
      );
    }

    return (
      <div className="vflow-node">
        <div className="step-list" style={{ marginTop: 0 }}>
          {renderStepItem(st, st.index)}
        </div>
      </div>
    );
  }

  const rawSetup = detail.raw_setup_steps ?? [];
  const rawTeardown = detail.raw_teardown_steps ?? [];
  const mainItems = detail.main_items ?? [];
  const endRules = expectationsRules.filter((r) => r.at === "");
  const hasLoop = mainItems.some((item) => item.kind === "loop");

  // Group consecutive top-level non-loop Main items so plain steps stay compact
  type TopFlowBlock =
    | { kind: "segments"; key: string; segments: FlowSegment[] }
    | { kind: "loop"; key: string; label: string; steps: StepView[] };

  const topBlocks: TopFlowBlock[] = [];
  let topPlainSteps: StepView[] = [];
  let topStepStart = 1;

  const flushTopSteps = () => {
    if (topPlainSteps.length > 0) {
      topBlocks.push({
        kind: "segments",
        key: `main-top-${topStepStart}`,
        segments: groupStepsIntoSegments(topPlainSteps, `main-top-${topStepStart}`),
      });
      topPlainSteps = [];
    }
  };

  mainItems.forEach((item) => {
    if (item.kind === "loop") {
      flushTopSteps();
      topBlocks.push({
        kind: "loop",
        key: `loop-${item.index}`,
        label: item.label || `loop#${item.index}`,
        steps: item.steps,
      });
    } else if (item.step) {
      if (topPlainSteps.length === 0) {
        topStepStart = item.index;
      }
      topPlainSteps.push(item.step);
    }
  });
  flushTopSteps();

  const noLoopPreviewParams = hasLoop ? {} : computePreviewParams(topPlainSteps, "main-top");

  return (
    <div className="card card-pad">
      <div className="fp-pattern-header" style={{ marginBottom: 14 }}>
        <div>
          <h3 style={{ margin: 0, fontSize: 15 }}>インタラクティブ・シナリオフロー</h3>
          <div style={{ fontSize: 12, color: "#64748b", marginTop: 2 }}>
            ノード内の Pattern 分岐や選択肢をクリックすると、埋め込み手順と Checkpoint の一致条件がリアルタイムに切り替わります。
          </div>
        </div>
      </div>

      <div className="vflow-canvas">
        <div className="vflow-terminal is-start">
          <span>開始</span>
          <span className="vflow-terminal-url">{detail.url}</span>
        </div>

        {rawSetup.length > 0 && (
          <>
            <div className="vflow-connector" />
            <div className="vflow-node is-func">
              <div className="vflow-node-header">
                <span className="vflow-node-title">Setup ({rawSetup.length}件)</span>
              </div>
              <div style={{ marginTop: 8, display: "flex", flexDirection: "column", gap: 8 }}>
                {groupStepsIntoSegments(rawSetup, "raw-setup").map((seg) => (
                  <Fragment key={seg.slotKey}>{renderSegmentNode(seg, {})}</Fragment>
                ))}
              </div>
            </div>
          </>
        )}

        {topBlocks.map((block) => {
          if (block.kind === "segments") {
            return block.segments.map((seg) => (
              <Fragment key={seg.slotKey}>
                <div className="vflow-connector" />
                {renderSegmentNode(seg, noLoopPreviewParams)}
              </Fragment>
            ));
          }

          const loopPreviewParams = computePreviewParams(block.steps, block.key);
          const loopSegments = groupStepsIntoSegments(block.steps, block.key);

          return (
            <Fragment key={block.key}>
              <div className="vflow-connector" />
              <div className="vflow-loop-box">
                <div className="vflow-loop-header">
                  <div className="vflow-node-title-wrap">
                    <Repeat size={15} />
                    <span>LOOP: {block.label}</span>
                  </div>
                  <span className="chip">{detail.cases.length} パターン展開</span>
                </div>

                <div className="vflow-loop-body">
                  {loopSegments.map((seg, sIdx) => (
                    <Fragment key={seg.slotKey}>
                      {sIdx > 0 && <div className="vflow-connector" />}
                      {renderSegmentNode(seg, loopPreviewParams)}
                    </Fragment>
                  ))}

                  {endRules.length > 0 && (
                    <>
                      <div className="vflow-connector" />
                      <div className="vflow-node is-checkpoint">
                        <div className="vflow-node-header">
                          <div className="vflow-node-title-wrap">
                            <Flag size={15} className="vflow-icon-checkpoint" />
                            <span className="vflow-node-title">ループ末尾 Expectations</span>
                          </div>
                          <span className="chip">{endRules.length}件</span>
                        </div>
                        {renderRulesBlock(endRules, loopPreviewParams)}
                      </div>
                    </>
                  )}
                </div>
              </div>
            </Fragment>
          );
        })}

        {!hasLoop && endRules.length > 0 && (
          <>
            <div className="vflow-connector" />
            <div className="vflow-node is-checkpoint">
              <div className="vflow-node-header">
                <div className="vflow-node-title-wrap">
                  <Flag size={15} className="vflow-icon-checkpoint" />
                  <span className="vflow-node-title">末尾 Expectations</span>
                </div>
                <span className="chip">{endRules.length}件</span>
              </div>
              {renderRulesBlock(endRules, noLoopPreviewParams)}
            </div>
          </>
        )}

        {rawTeardown.length > 0 && (
          <>
            <div className="vflow-connector" />
            <div className="vflow-node is-func">
              <div className="vflow-node-header">
                <span className="vflow-node-title">Teardown ({rawTeardown.length}件)</span>
              </div>
              <div style={{ marginTop: 8, display: "flex", flexDirection: "column", gap: 8 }}>
                {groupStepsIntoSegments(rawTeardown, "raw-teardown").map((seg) => (
                  <Fragment key={seg.slotKey}>{renderSegmentNode(seg, {})}</Fragment>
                ))}
              </div>
            </div>
          </>
        )}

        <div className="vflow-connector" />
        <div className="vflow-terminal is-end">
          <span>終了</span>
        </div>
      </div>
    </div>
  );
}
