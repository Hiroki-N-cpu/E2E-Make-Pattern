import type {
  HealthResponse,
  RunCreateRequest,
  RunDetail,
  RunListResponse,
  RunSummary,
  ScenarioDetail,
  ScenarioSummary,
} from "./types";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (typeof data?.detail === "string") {
        message = data.detail;
      } else if (data?.detail) {
        message = JSON.stringify(data.detail);
      }
    } catch {
      // keep default HTTP status message
    }
    throw new Error(message);
  }

  return res.json() as Promise<T>;
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/api/health");
}

export function fetchScenarios(): Promise<ScenarioSummary[]> {
  return requestJson<ScenarioSummary[]>("/api/scenarios");
}

export function fetchScenarioDetail(name: string): Promise<ScenarioDetail> {
  return requestJson<ScenarioDetail>(`/api/scenarios/${encodeURIComponent(name)}`);
}

export function fetchRuns(scenario?: string): Promise<RunListResponse> {
  const qs = scenario ? `?scenario=${encodeURIComponent(scenario)}` : "";
  return requestJson<RunListResponse>(`/api/runs${qs}`);
}

export function fetchRunDetail(runId: number): Promise<RunDetail> {
  return requestJson<RunDetail>(`/api/runs/${runId}`);
}

export function startRun(payload: RunCreateRequest): Promise<RunSummary> {
  return requestJson<RunSummary>("/api/runs", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function cancelRun(runId: number): Promise<RunSummary> {
  return requestJson<RunSummary>(`/api/runs/${runId}/cancel`, {
    method: "POST",
  });
}

export function deleteRun(runId: number): Promise<{ deleted: number }> {
  return requestJson<{ deleted: number }>(`/api/runs/${runId}`, {
    method: "DELETE",
  });
}
