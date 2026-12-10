import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  FileCode2,
  History,
  Loader2,
  RefreshCw,
} from "lucide-react";
import {
  fetchHealth,
  fetchRuns,
  fetchScenarioDetail,
  fetchScenarios,
  startRun,
} from "./api";
import { RunsView } from "./components/RunsView";
import { ScenarioView } from "./components/ScenarioView";
import type { RunSummary, ScenarioDetail, ScenarioSummary } from "./types";

export default function App() {
  const [page, setPage] = useState<"scenarios" | "runs">("scenarios");
  const [scenarios, setScenarios] = useState<ScenarioSummary[]>([]);
  const [selectedScenario, setSelectedScenario] = useState<string | null>(null);
  const [scenarioDetail, setScenarioDetail] = useState<ScenarioDetail | null>(null);
  const [scenarioLoading, setScenarioLoading] = useState(false);
  const [scenarioError, setScenarioError] = useState<string | null>(null);

  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [activeRunId, setActiveRunId] = useState<number | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null);
  const [dbKind, setDbKind] = useState<string>("sqlite");
  const [globalError, setGlobalError] = useState<string | null>(null);

  const loadScenariosAndHealth = useCallback(async () => {
    try {
      const [scList, health] = await Promise.all([
        fetchScenarios(),
        fetchHealth(),
      ]);
      setScenarios(scList);
      setActiveRunId(health.active_run_id);
      setDbKind(health.database);
      setSelectedScenario((prev) => {
        if (prev && scList.some((s) => s.name === prev)) return prev;
        const preferred = scList.find((s) => s.name === "v2_demo.yml") ?? scList[0];
        return preferred ? preferred.name : null;
      });
    } catch (err) {
      setGlobalError(
        err instanceof Error ? err.message : "シナリオ一覧の取得に失敗しました"
      );
    }
  }, []);

  const loadRuns = useCallback(async () => {
    try {
      const res = await fetchRuns();
      setRuns(res.runs);
      setActiveRunId(res.active_run_id);
    } catch (err) {
      setGlobalError(
        err instanceof Error ? err.message : "実行履歴の取得に失敗しました"
      );
    }
  }, []);

  useEffect(() => {
    loadScenariosAndHealth();
    loadRuns();
  }, [loadScenariosAndHealth, loadRuns]);

  useEffect(() => {
    let cancelled = false;
    if (!selectedScenario) {
      setScenarioDetail(null);
      return;
    }

    async function loadDetail() {
      if (!selectedScenario) return;
      setScenarioLoading(true);
      setScenarioError(null);
      try {
        const res = await fetchScenarioDetail(selectedScenario);
        if (!cancelled) {
          setScenarioDetail(res);
        }
      } catch (err) {
        if (!cancelled) {
          setScenarioDetail(null);
          setScenarioError(
            err instanceof Error ? err.message : "シナリオ読み込みに失敗しました"
          );
        }
      } finally {
        if (!cancelled) setScenarioLoading(false);
      }
    }

    loadDetail();
    return () => {
      cancelled = true;
    };
  }, [selectedScenario]);

  // Background poll while an active run is running
  useEffect(() => {
    if (activeRunId === null) return;
    const timer = window.setInterval(() => {
      loadRuns();
      loadScenariosAndHealth();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [activeRunId, loadRuns, loadScenariosAndHealth]);

  async function handleStartRun(payload: {
    scenario: string;
    case_ids?: string[];
    only?: Record<string, string>;
  }) {
    setGlobalError(null);
    try {
      const created = await startRun(payload);
      setActiveRunId(created.id);
      setSelectedRunId(created.id);
      setPage("runs");
      await loadRuns();
    } catch (err) {
      setGlobalError(
        err instanceof Error ? err.message : "テスト実行の開始に失敗しました"
      );
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-title">
            <Activity size={20} color="#60a5fa" />
            <span>Browser Operation</span>
          </div>
          <div className="brand-sub">ケース設計・実行ダッシュボード</div>
        </div>

        <nav className="nav-section">
          <button
            type="button"
            className={`nav-btn ${page === "scenarios" ? "active" : ""}`}
            onClick={() => setPage("scenarios")}
          >
            <span className="nav-btn-left">
              <FileCode2 size={16} />
              <span>シナリオ & ケース</span>
            </span>
            <span>{scenarios.length}</span>
          </button>

          <button
            type="button"
            className={`nav-btn ${page === "runs" ? "active" : ""}`}
            onClick={() => setPage("runs")}
          >
            <span className="nav-btn-left">
              <History size={16} />
              <span>実行履歴</span>
            </span>
            <span>{runs.length}</span>
          </button>
        </nav>

        <div className="sidebar-scenarios">
          <div className="sidebar-heading">
            <span>シナリオファイル</span>
            <button
              type="button"
              className="icon-btn"
              title="再読み込み"
              onClick={() => {
                loadScenariosAndHealth();
                loadRuns();
              }}
            >
              <RefreshCw size={13} />
            </button>
          </div>

          <div className="scenario-list">
            {scenarios.map((sc) => {
              const isSelected = page === "scenarios" && selectedScenario === sc.name;
              const lastStatus = sc.last_run?.status;
              return (
                <button
                  type="button"
                  key={sc.name}
                  className={`scenario-item ${isSelected ? "active" : ""}`}
                  onClick={() => {
                    setSelectedScenario(sc.name);
                    setPage("scenarios");
                  }}
                >
                  <div className="scenario-item-top">
                    <span className="scenario-item-name">{sc.name}</span>
                    {lastStatus && <span className={`status-dot ${lastStatus}`} />}
                  </div>
                  <div className="scenario-item-meta">
                    <span>
                      {sc.parse_error ? "構文エラー" : `${sc.case_count} ケース`}
                    </span>
                    {sc.last_run && (
                      <span>
                        前回 {sc.last_run.passed_cases}/{sc.last_run.total_cases}
                      </span>
                    )}
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        <div className="sidebar-footer">
          <span>DB: {dbKind}</span>
          <span>FastAPI + React</span>
        </div>
      </aside>

      <main className="main-area">
        {activeRunId !== null && (
          <div className="live-banner">
            <div className="live-banner-left">
              <Loader2 size={16} className="spin" />
              <span>テスト実行中 (Run #{activeRunId})</span>
            </div>
            <button
              type="button"
              className="btn btn-sm btn-ghost-dark"
              onClick={() => {
                setSelectedRunId(activeRunId);
                setPage("runs");
              }}
            >
              進捗を見る
            </button>
          </div>
        )}

        <div className="workspace-content">
          {globalError && (
            <div className="alert alert-danger">
              <div>{globalError}</div>
            </div>
          )}

          {page === "scenarios" ? (
            <ScenarioView
              detail={scenarioDetail}
              loading={scenarioLoading}
              error={scenarioError}
              activeRunId={activeRunId}
              onStartRun={handleStartRun}
            />
          ) : (
            <RunsView
              runs={runs}
              scenarios={scenarios}
              selectedRunId={selectedRunId}
              onSelectRun={setSelectedRunId}
              onRefreshRuns={loadRuns}
            />
          )}
        </div>
      </main>
    </div>
  );
}
