import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Ban,
  Image as ImageIcon,
  RefreshCw,
  Terminal,
  Trash2,
  X,
} from "lucide-react";
import { cancelRun, deleteRun, fetchRunDetail } from "../api";
import type { RunDetail, RunSummary, ScenarioSummary } from "../types";
import { StatusBadge } from "./StatusBadge";

interface RunsViewProps {
  runs: RunSummary[];
  scenarios: ScenarioSummary[];
  selectedRunId: number | null;
  onSelectRun: (runId: number | null) => void;
  onRefreshRuns: (scenarioFilter?: string) => Promise<void>;
}

function formatDuration(ms: number | null): string {
  if (ms === null || ms === undefined) return "-";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

function formatDateTime(iso: string | null): string {
  if (!iso) return "-";
  const normalized = iso.endsWith("Z") ? iso : `${iso}Z`;
  const d = new Date(normalized);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("ja-JP");
}

export function RunsView({
  runs,
  scenarios,
  selectedRunId,
  onSelectRun,
  onRefreshRuns,
}: RunsViewProps) {
  const [scenarioFilter, setScenarioFilter] = useState("");
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [showLog, setShowLog] = useState(false);
  const [lightboxUrl, setLightboxUrl] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState(false);

  const filteredRuns = useMemo(() => {
    if (!scenarioFilter) return runs;
    return runs.filter((r) => r.scenario === scenarioFilter);
  }, [runs, scenarioFilter]);

  useEffect(() => {
    if (selectedRunId === null && filteredRuns.length > 0) {
      onSelectRun(filteredRuns[0].id);
    }
  }, [selectedRunId, filteredRuns, onSelectRun]);

  useEffect(() => {
    let cancelled = false;
    if (selectedRunId === null) {
      setDetail(null);
      setDetailError(null);
      return;
    }

    async function loadDetail() {
      if (selectedRunId === null) return;
      try {
        const res = await fetchRunDetail(selectedRunId);
        if (!cancelled) {
          setDetail(res);
          setDetailError(null);
        }
      } catch (err) {
        if (!cancelled) {
          setDetailError(err instanceof Error ? err.message : "詳細取得に失敗しました");
        }
      }
    }

    loadDetail();
    return () => {
      cancelled = true;
    };
  }, [selectedRunId]);

  const isRunning =
    detail !== null &&
    (detail.status === "running" || detail.status === "pending" || detail.is_active);

  useEffect(() => {
    if (!isRunning || selectedRunId === null) return;
    const timer = window.setInterval(async () => {
      try {
        const [nextDetail] = await Promise.all([
          fetchRunDetail(selectedRunId),
          onRefreshRuns(),
        ]);
        setDetail(nextDetail);
      } catch {
        // ignore transient polling errors
      }
    }, 1500);
    return () => window.clearInterval(timer);
  }, [isRunning, selectedRunId, onRefreshRuns]);

  async function handleCancel(runId: number) {
    setBusyAction(true);
    try {
      await cancelRun(runId);
      const updated = await fetchRunDetail(runId);
      setDetail(updated);
      await onRefreshRuns();
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : "中止に失敗しました");
    } finally {
      setBusyAction(false);
    }
  }

  async function handleDelete(runId: number) {
    setBusyAction(true);
    try {
      await deleteRun(runId);
      if (selectedRunId === runId) {
        onSelectRun(null);
      }
      await onRefreshRuns();
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : "削除に失敗しました");
    } finally {
      setBusyAction(false);
    }
  }

  const progressPct =
    detail && detail.total_cases > 0
      ? Math.round((detail.completed_cases / detail.total_cases) * 100)
      : 0;
  const passRate =
    detail && detail.total_cases > 0
      ? Math.round((detail.passed_cases / detail.total_cases) * 100)
      : 0;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">実行履歴 & 結果レポート</h1>
          <p className="page-subtitle">
            CLI・Web UI からのテスト実行結果、失敗ステップ、エラースクリーンショットを管理します。
          </p>
        </div>
        <div className="btn-group">
          <select
            aria-label="シナリオで絞り込む"
            value={scenarioFilter}
            onChange={(e) => setScenarioFilter(e.target.value)}
            style={{
              padding: "7px 10px",
              borderRadius: 8,
              border: "1px solid #cbd5e1",
              background: "#ffffff",
              fontSize: 13,
            }}
          >
            <option value="">全シナリオ</option>
            {scenarios.map((sc) => (
              <option key={sc.name} value={sc.name}>
                {sc.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn"
            onClick={() => onRefreshRuns()}
          >
            <RefreshCw size={14} />
            更新
          </button>
        </div>
      </div>

      <div className="runs-layout">
        <div className="card run-list-card">
          {filteredRuns.length === 0 ? (
            <div className="empty-state">
              実行履歴はまだありません。シナリオ画面の「実行」ボタン、または CLI からテストを実行しください。
            </div>
          ) : (
            filteredRuns.map((run) => (
              <button
                type="button"
                key={run.id}
                className={`run-list-item ${selectedRunId === run.id ? "active" : ""}`}
                onClick={() => onSelectRun(run.id)}
              >
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                  <span style={{ fontWeight: 700, fontSize: 13.5 }}>
                    #{run.id} {run.scenario}
                  </span>
                  <StatusBadge status={run.status} />
                </div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8, fontSize: 12, color: "#475569" }}>
                  <span>PASS {run.passed_cases} / {run.total_cases}</span>
                  {run.failed_cases > 0 && (
                    <span style={{ color: "#b91c1c", fontWeight: 700 }}>
                      FAIL {run.failed_cases}
                    </span>
                  )}
                  <span>{formatDuration(run.duration_ms)}</span>
                  <span className="chip">{run.trigger}</span>
                </div>
                {run.filter_summary && (
                  <div style={{ fontSize: 11.5, color: "#64748b" }} className="mono">
                    {run.filter_summary}
                  </div>
                )}
                <div style={{ fontSize: 11.5, color: "#64748b" }}>
                  {formatDateTime(run.started_at)}
                </div>
              </button>
            ))
          )}
        </div>

        <div>
          {detailError && (
            <div className="alert alert-danger">
              <AlertTriangle size={18} />
              <div>{detailError}</div>
            </div>
          )}

          {!detail ? (
            <div className="card empty-state">
              左のリストから実行履歴を選択してください。
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div className="card card-pad">
                <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 12 }}>
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                      <h2 style={{ margin: 0, fontSize: 18 }}>
                        Run #{detail.id}: {detail.scenario}
                      </h2>
                      <StatusBadge status={detail.status} />
                    </div>
                    <div style={{ marginTop: 4, fontSize: 12.5, color: "#475569" }}>
                      開始: {formatDateTime(detail.started_at)} / トリガー: {detail.trigger}
                      {detail.filter_summary ? ` / 条件: ${detail.filter_summary}` : ""}
                    </div>
                  </div>

                  <div className="btn-group">
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => setShowLog((v) => !v)}
                    >
                      <Terminal size={13} />
                      {showLog ? "ログを閉じる" : "実行ログ"}
                    </button>
                    {isRunning ? (
                      <button
                        type="button"
                        className="btn btn-sm btn-danger"
                        disabled={busyAction}
                        onClick={() => handleCancel(detail.id)}
                      >
                        <Ban size={13} />
                        実行を中止
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={busyAction}
                        onClick={() => handleDelete(detail.id)}
                      >
                        <Trash2 size={13} />
                        履歴を削除
                      </button>
                    )}
                  </div>
                </div>

                {isRunning && (
                  <div style={{ marginTop: 12 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, fontWeight: 600 }}>
                      <span>
                        進捗: {detail.completed_cases} / {detail.total_cases} ケース完了
                      </span>
                      <span>{progressPct}%</span>
                    </div>
                    <div className="progress-track">
                      <div
                        className={`progress-fill ${detail.failed_cases > 0 ? "has-fail" : ""}`}
                        style={{ width: `${progressPct}%` }}
                      />
                    </div>
                  </div>
                )}

                {detail.error_message && (
                  <div className="alert alert-danger" style={{ marginTop: 12, marginBottom: 0 }}>
                    <AlertTriangle size={17} style={{ flexShrink: 0, marginTop: 2 }} />
                    <div className="mono" style={{ fontSize: 12.5 }}>
                      {detail.error_message}
                    </div>
                  </div>
                )}
              </div>

              <div className="kpi-grid" style={{ marginBottom: 0 }}>
                <div className="kpi-card">
                  <div className="kpi-label">総ケース</div>
                  <div className="kpi-value">{detail.total_cases}</div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-label">合格 (PASS)</div>
                  <div className="kpi-value" style={{ color: "#15803d" }}>
                    {detail.passed_cases}
                  </div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-label">失敗 (FAIL)</div>
                  <div className="kpi-value" style={{ color: "#b91c1c" }}>
                    {detail.failed_cases}
                  </div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-label">合格率</div>
                  <div className="kpi-value">{passRate}%</div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-label">所要時間</div>
                  <div className="kpi-value" style={{ fontSize: 18 }}>
                    {formatDuration(detail.duration_ms)}
                  </div>
                </div>
              </div>

              {showLog && (
                <div className="card card-pad">
                  <h3 style={{ margin: "0 0 8px", fontSize: 14 }}>
                    ランナー標準出力ログ
                  </h3>
                  <pre className="code-block">
                    {detail.log_text || "(ログはまだ出力されていません)"}
                  </pre>
                </div>
              )}

              <div className="card table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>状態</th>
                      <th>Case ID</th>
                      <th>パラメータ</th>
                      <th>所要時間</th>
                      <th>エラー詳細 / 失敗箇所</th>
                      <th>スクショ</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.cases.map((cr) => (
                      <tr key={cr.id}>
                        <td className="mono">{cr.case_index}</td>
                        <td>
                          <StatusBadge status={cr.status} />
                        </td>
                        <td className="mono" style={{ fontSize: 12 }}>
                          {cr.case_id}
                        </td>
                        <td>
                          <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                            {Object.entries(cr.params).map(([k, v]) => (
                              <span className="chip" key={k}>
                                <span>{k}:</span>
                                <strong>{v}</strong>
                              </span>
                            ))}
                          </div>
                        </td>
                        <td style={{ whiteSpace: "nowrap" }}>
                          {formatDuration(cr.duration_ms)}
                        </td>
                        <td style={{ maxWidth: 360 }}>
                          {cr.error_message ? (
                            <div style={{ fontSize: 12 }}>
                              {cr.failed_step !== null && (
                                <div style={{ color: "#991b1b", fontWeight: 700, marginBottom: 2 }}>
                                  Step #{cr.failed_step}: {cr.failed_action}
                                </div>
                              )}
                              <div className="mono" style={{ color: "#7f1d1d", wordBreak: "break-word" }}>
                                {cr.error_message}
                              </div>
                            </div>
                          ) : (
                            <span style={{ color: "#94a3b8" }}>-</span>
                          )}
                        </td>
                        <td>
                          {cr.screenshot_url ? (
                            <button
                              type="button"
                              className="thumb-btn"
                              onClick={() => setLightboxUrl(cr.screenshot_url)}
                              title="スクリーンショットを拡大表示"
                            >
                              <img
                                className="thumb-img"
                                src={cr.screenshot_url}
                                alt={`Case ${cr.case_index} screenshot`}
                              />
                              <ImageIcon size={13} style={{ marginRight: 4, color: "#475569" }} />
                            </button>
                          ) : (
                            <span style={{ color: "#94a3b8" }}>-</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </div>

      {lightboxUrl && (
        <div
          className="modal-backdrop"
          onClick={() => setLightboxUrl(null)}
          role="dialog"
          aria-modal="true"
        >
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <span>失敗時スクリーンショット</span>
              <button
                type="button"
                className="icon-btn"
                onClick={() => setLightboxUrl(null)}
                aria-label="閉じる"
              >
                <X size={18} />
              </button>
            </div>
            <div className="modal-body">
              <img src={lightboxUrl} alt="Failure screenshot" />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
