import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  Clock,
  Loader2,
  SkipForward,
  XCircle,
} from "lucide-react";

interface StatusBadgeProps {
  status: string;
}

const LABELS: Record<string, string> = {
  passed: "合格",
  failed: "失敗",
  running: "実行中",
  pending: "待機中",
  cancelled: "中止",
  error: "エラー",
  skipped: "スキップ",
};

export function StatusBadge({ status }: StatusBadgeProps) {
  const normalized = status.toLowerCase();
  const label = LABELS[normalized] ?? status;

  let icon = <Clock size={13} />;
  if (normalized === "passed") icon = <CheckCircle2 size={13} />;
  else if (normalized === "failed") icon = <XCircle size={13} />;
  else if (normalized === "error") icon = <AlertTriangle size={13} />;
  else if (normalized === "running") icon = <Loader2 size={13} className="spin" />;
  else if (normalized === "cancelled") icon = <Ban size={13} />;
  else if (normalized === "skipped") icon = <SkipForward size={13} />;

  return (
    <span className={`status-badge status-${normalized}`}>
      {icon}
      <span>{label}</span>
    </span>
  );
}
